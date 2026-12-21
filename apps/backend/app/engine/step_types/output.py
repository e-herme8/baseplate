"""Output nodes: validate (data-quality gate) and export_excel (writes a file)."""

import os
import uuid
from typing import Any, Dict, List

from app.engine.base import InputSpec, OutputSpec, StepExecutionContext, StepOutput, StepType
from app.engine.excel_io import write_workbook
from app.engine.registry import get_step_registry


def _num(value: Any) -> Any:
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


class ValidateStep(StepType):
    type_id = "validate"
    display_name = "Validate"
    description = "Check data-quality rules and emit a pass/fail report per rule."
    icon = "shield-check"
    category = "validate"

    input_schema = {"data": InputSpec("data", "Rows to check")}
    output_schema = {
        "data": OutputSpec("data", "Rows passed through unchanged", "table"),
        "report": OutputSpec("report", "Rule results", "validation"),
    }
    config_schema = {
        "type": "object",
        "properties": {
            "rules": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "field": {"type": "string"},
                        "check": {
                            "type": "string",
                            "enum": ["not_null", "unique", "positive", "non_negative", "range", "min", "max"],
                        },
                        "min": {"type": "number"},
                        "max": {"type": "number"},
                    },
                    "required": ["field", "check"],
                },
            },
            "fail_on_error": {"type": "boolean"},
        },
        "required": ["rules"],
    }

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = ctx.table("data")
        report: List[Dict[str, Any]] = []

        for rule in ctx.config.get("rules") or []:
            field = rule["field"]
            check = rule["check"]
            values = [r.get(field) for r in rows]
            failures: List[int] = []

            if check == "not_null":
                failures = [i for i, v in enumerate(values) if v in (None, "")]
            elif check == "unique":
                seen: Dict[Any, int] = {}
                for i, v in enumerate(values):
                    if v in seen:
                        failures.append(i)
                    seen[v] = i
            elif check in ("positive", "non_negative"):
                for i, v in enumerate(values):
                    number = _num(v)
                    if number is None or (number <= 0 if check == "positive" else number < 0):
                        failures.append(i)
            elif check in ("range", "min", "max"):
                low = rule.get("min", rule.get("min", None) if check == "min" else None)
                high = rule.get("max", None)
                for i, v in enumerate(values):
                    number = _num(v)
                    if number is None:
                        failures.append(i)
                    elif check in ("range", "min") and low is not None and number < low:
                        failures.append(i)
                    elif check in ("range", "max") and high is not None and number > high:
                        failures.append(i)

            report.append({
                "field": field,
                "check": check,
                "rows_checked": len(rows),
                "failures": len(failures),
                "passed": len(failures) == 0,
                "sample_row_indexes": failures[:5],
            })

        failed = [r for r in report if not r["passed"]]
        if failed and ctx.config.get("fail_on_error"):
            raise ValueError(
                "validation failed: " + ", ".join(f"{r['field']} ({r['check']}, {r['failures']} rows)" for r in failed)
            )

        derived = {k: v for outs in ctx.inputs.values() for o in outs
                   for k, v in (o.metadata.get("derived_columns") or {}).items()}

        return {
            "data": StepOutput("data", "table", rows, len(rows),
                               {"derived_columns": derived} if derived else {}),
            "report": StepOutput("report", "validation", report, len(report),
                                 {"passed": not failed}),
        }


class ExportExcelStep(StepType):
    type_id = "export_excel"
    display_name = "Export Excel"
    description = "Write the incoming table to a formatted .xlsx file you can download."
    icon = "download"
    category = "output"

    input_schema = {"data": InputSpec("data", "Rows to export")}
    output_schema = {"file": OutputSpec("file", "Written workbook", "file_ref")}
    config_schema = {
        "type": "object",
        "properties": {
            "sheet_name": {"type": "string"},
            "filename": {"type": "string"},
            "live_formulas": {
                "type": "boolean",
                "description": "Write derived columns as real Excel formulas (recalculating)",
            },
        },
    }

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = ctx.table("data")
        sheet_name = ctx.config.get("sheet_name") or "Output"
        filename = ctx.config.get("filename") or f"export-{uuid.uuid4().hex[:8]}.xlsx"

        # Lineage carried down the DAG: which columns came from a formula.
        derived = {k: v for outs in ctx.inputs.values() for o in outs
                   for k, v in (o.metadata.get("derived_columns") or {}).items()}
        use_live = ctx.config.get("live_formulas", True)

        blobs = {sheet_name: rows}
        # Pass through any other table outputs wired into this step.
        for key, outs in ctx.inputs.items():
            for out in outs:
                if out.data_type == "table" and key != "data":
                    blobs[key] = out.data or []

        data = write_workbook(
            list(blobs.items()),
            title=filename,
            live_formulas=derived if use_live else None,
        )
        os.makedirs(ctx.files_dir, exist_ok=True)
        path = os.path.join(ctx.files_dir, filename)
        with open(path, "wb") as fh:
            fh.write(data)

        return {
            "file": StepOutput(
                "file", "file_ref", {"filename": filename, "path": path,
                                     "bytes": len(data), "rows": len(rows),
                                     "live_formulas": sorted(derived) if use_live else []},
                len(rows),
            )
        }


for _cls in (ValidateStep, ExportExcelStep):
    get_step_registry().register(_cls())
