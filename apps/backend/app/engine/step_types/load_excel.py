"""load_excel — the input node. Reads one sheet from an uploaded workbook."""

import os
from typing import Any, Dict

from app.engine.base import InputSpec, OutputSpec, StepExecutionContext, StepOutput, StepType
from app.engine.excel_io import read_workbook, sheet_summary
from app.engine.registry import get_step_registry


class LoadExcelStep(StepType):
    type_id = "load_excel"
    display_name = "Load Excel"
    description = "Read a sheet (or CSV) from an uploaded workbook and emit it as a table."
    icon = "file-spreadsheet"
    category = "input"

    input_schema: Dict[str, InputSpec] = {}
    output_schema = {"data": OutputSpec("data", "Sheet contents as rows", "table")}
    config_schema = {
        "type": "object",
        "properties": {
            "file_ref": {"type": "string", "description": "Uploaded file reference"},
            "sheet": {"type": "string", "description": "Sheet name (blank = first sheet)"},
            "header_row": {"type": "integer", "description": "Header row index (0-based)"},
        },
        "required": ["file_ref"],
    }

    def describe(self, config: Dict[str, Any]) -> str:
        return f"Read '{config.get('sheet') or 'first sheet'}' from {config.get('file_ref', '—')}"

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        ref = ctx.config.get("file_ref", "")
        path = ref if os.path.isabs(ref) else os.path.join(ctx.files_dir, os.path.basename(ref))
        if not os.path.exists(path):
            raise FileNotFoundError(f"workbook not found: {ref}")

        with open(path, "rb") as fh:
            sheets = read_workbook(fh.read(), os.path.basename(path))

        wanted = (ctx.config.get("sheet") or "").strip()
        if wanted and wanted in sheets:
            rows = sheets[wanted]
        elif wanted:
            raise ValueError(f"sheet '{wanted}' not found; available: {list(sheets)}")
        else:
            rows = next(iter(sheets.values()), [])

        return {
            "data": StepOutput(
                "data", "table", rows, len(rows),
                {"sheet": wanted or next(iter(sheets), ""), "sheets": sheet_summary(sheets)},
            )
        }


class ManualEntryStep(StepType):
    type_id = "manual_entry"
    display_name = "Manual Entry"
    description = "Start a branch from literal rows typed in the config (no file needed)."
    icon = "pencil"
    category = "input"

    input_schema: Dict[str, InputSpec] = {}
    output_schema = {"data": OutputSpec("data", "Rows from config", "table")}
    config_schema = {
        "type": "object",
        "properties": {"rows": {"type": "array", "description": "List of objects"}},
        "required": ["rows"],
    }

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = ctx.config.get("rows") or []
        return {"data": StepOutput("data", "table", rows, len(rows))}


get_step_registry().register(LoadExcelStep())
get_step_registry().register(ManualEntryStep())
