"""Compute nodes: aggregate, pivot, formula, ai_classify."""

from typing import Any, Dict, List

from app.engine.base import InputSpec, OutputSpec, StepExecutionContext, StepOutput, StepType
from app.engine.formula import FormulaError, evaluate
from app.engine.registry import get_step_registry


def _num(value: Any) -> Any:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


class AggregateStep(StepType):
    type_id = "aggregate"
    display_name = "Aggregate"
    description = "Group rows and compute sum / avg / count / min / max."
    icon = "bar-chart-3"
    category = "calculate"

    input_schema = {"data": InputSpec("data", "Rows to aggregate")}
    output_schema = {"data": OutputSpec("data", "One row per group", "table")}
    config_schema = {
        "type": "object",
        "properties": {
            "group_by": {"type": "array", "items": {"type": "string"}},
            "aggregations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "field": {"type": "string"},
                        "function": {"type": "string", "enum": ["sum", "avg", "count", "min", "max"]},
                        "alias": {"type": "string"},
                    },
                    "required": ["field", "function"],
                },
            },
        },
        "required": ["group_by", "aggregations"],
    }

    def describe(self, config: Dict[str, Any]) -> str:
        aggs = ", ".join(
            f"{a.get('function')}({a.get('field')})" for a in config.get("aggregations", [])
        )
        return f"Group by {config.get('group_by')} then {aggs or 'no aggregation'}"

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = ctx.table("data")
        group_by: List[str] = ctx.config.get("group_by") or []
        aggs: List[Dict[str, Any]] = ctx.config.get("aggregations") or []

        groups: Dict[tuple, List[Dict[str, Any]]] = {}
        for row in rows:
            key = tuple(str(row.get(g)) for g in group_by)
            groups.setdefault(key, []).append(row)

        out: List[Dict[str, Any]] = []
        for key, bucket in groups.items():
            record: Dict[str, Any] = {g: bucket[0].get(g) for g in group_by}
            for agg in aggs:
                field = agg["field"]
                func = agg["function"]
                alias = agg.get("alias") or f"{func}_{field}"
                values = [_num(r.get(field)) for r in bucket]
                numbers = [v for v in values if v is not None]
                if func == "count":
                    record[alias] = len(bucket)
                elif func == "sum":
                    record[alias] = sum(numbers) if numbers else 0
                elif func == "avg":
                    record[alias] = round(sum(numbers) / len(numbers), 4) if numbers else None
                elif func == "min":
                    record[alias] = min(numbers) if numbers else None
                elif func == "max":
                    record[alias] = max(numbers) if numbers else None
                else:
                    raise ValueError(f"unsupported aggregate '{func}'")
            out.append(record)

        out.sort(key=lambda r: str(tuple(r.get(g) for g in group_by)))
        return {"data": StepOutput("data", "table", out, len(out), {"groups": len(out)})}


class PivotStep(StepType):
    type_id = "pivot"
    display_name = "Pivot"
    description = "Spread one column's values into new columns (crosstab)."
    icon = "grid-3x3"
    category = "calculate"

    input_schema = {"data": InputSpec("data", "Long-form rows")}
    output_schema = {"data": OutputSpec("data", "Wide-form rows", "table")}
    config_schema = {
        "type": "object",
        "properties": {
            "row_keys": {"type": "array", "items": {"type": "string"}},
            "pivot_column": {"type": "string"},
            "value_column": {"type": "string"},
            "aggregation": {"type": "string", "enum": ["sum", "count", "avg", "min", "max"]},
        },
        "required": ["row_keys", "pivot_column", "value_column"],
    }

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = ctx.table("data")
        row_keys: List[str] = ctx.config["row_keys"]
        pivot_col: str = ctx.config["pivot_column"]
        value_col: str = ctx.config["value_column"]
        agg = ctx.config.get("aggregation", "sum")

        matrix: Dict[tuple, Dict[str, List[float]]] = {}
        pivot_values: List[str] = []
        for row in rows:
            key = tuple(str(row.get(k)) for k in row_keys)
            pv = str(row.get(pivot_col))
            if pv not in pivot_values:
                pivot_values.append(pv)
            number = _num(row.get(value_col))
            bucket = matrix.setdefault(key, {}).setdefault(pv, [])
            if number is not None:
                bucket.append(number)

        out: List[Dict[str, Any]] = []
        for key, by_pivot in matrix.items():
            record: Dict[str, Any] = {k: key[i] for i, k in enumerate(row_keys)}
            for pv in pivot_values:
                values = by_pivot.get(pv, [])
                if agg == "count":
                    record[pv] = len(values)
                elif not values:
                    record[pv] = None
                elif agg == "sum":
                    record[pv] = round(sum(values), 4)
                elif agg == "avg":
                    record[pv] = round(sum(values) / len(values), 4)
                elif agg == "min":
                    record[pv] = min(values)
                elif agg == "max":
                    record[pv] = max(values)
            out.append(record)

        out.sort(key=lambda r: str(tuple(r.get(k) for k in row_keys)))
        return {"data": StepOutput("data", "table", out, len(out), {"pivot_values": pivot_values})}


class FormulaStep(StepType):
    type_id = "formula"
    display_name = "Formula"
    description = "Add a computed column using {column} references and ROUND/ABS/MIN/MAX/IF."
    icon = "function-square"
    category = "calculate"

    input_schema = {"data": InputSpec("data", "Rows")}
    output_schema = {"data": OutputSpec("data", "Rows plus the computed column", "table")}
    config_schema = {
        "type": "object",
        "properties": {
            "target_column": {"type": "string"},
            "expression": {"type": "string", "description": "e.g. {units} * {unit_price} * (1 - {discount})"},
        },
        "required": ["target_column", "expression"],
    }

    def describe(self, config: Dict[str, Any]) -> str:
        return f"Compute {config.get('target_column')} = {config.get('expression')}"

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = ctx.table("data")
        target = ctx.config["target_column"]
        expression = ctx.config["expression"]
        out = []
        failures = 0
        for row in rows:
            try:
                value = evaluate(expression, row)
            except FormulaError:
                raise
            except Exception:  # noqa: BLE001 - a bad cell should not kill the run
                value = None
                failures += 1
            merged = dict(row)
            merged[target] = round(value, 4) if isinstance(value, float) else value
            out.append(merged)

        # Lineage: downstream export can turn this back into a live Excel formula.
        derived = {
            **{k: v for outs in ctx.inputs.values() for o in outs
               for k, v in (o.metadata.get("derived_columns") or {}).items()},
            target: expression,
        }
        return {"data": StepOutput("data", "table", out, len(out),
                                   {"blank_results": failures, "derived_columns": derived})}


class AiClassifyStep(StepType):
    """Deterministic keyword classifier.

    Deliberately not an LLM call: this keeps the demo runnable with no API key.
    Swap `_labels_for` for your model call and the rest of the DAG is unchanged —
    the node contract is identical (table in, table out).
    """

    type_id = "ai_classify"
    display_name = "Classify (AI)"
    description = "Assign a label per row from keyword rules. Swap in an LLM call for semantic tagging."
    icon = "sparkles"
    category = "calculate"

    input_schema = {"data": InputSpec("data", "Rows to classify")}
    output_schema = {"data": OutputSpec("data", "Rows with a label column", "table")}
    config_schema = {
        "type": "object",
        "properties": {
            "source_column": {"type": "string"},
            "target_column": {"type": "string"},
            "rules": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string"},
                        "keywords": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["label", "keywords"],
                },
            },
            "default_label": {"type": "string"},
        },
        "required": ["source_column", "rules"],
    }

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = ctx.table("data")
        source = ctx.config["source_column"]
        target = ctx.config.get("target_column") or "label"
        default = ctx.config.get("default_label", "Unclassified")
        rules = ctx.config.get("rules") or []

        out = []
        counts: Dict[str, int] = {}
        for row in rows:
            text = str(row.get(source) or "").lower()
            label = default
            for rule in rules:
                if any(str(kw).lower() in text for kw in rule.get("keywords", [])):
                    label = rule["label"]
                    break
            counts[label] = counts.get(label, 0) + 1
            merged = dict(row)
            merged[target] = label
            out.append(merged)

        return {"data": StepOutput("data", "table", out, len(out), {"label_counts": counts})}


for _cls in (AggregateStep, PivotStep, FormulaStep, AiClassifyStep):
    get_step_registry().register(_cls())
