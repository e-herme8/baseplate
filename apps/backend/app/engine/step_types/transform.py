"""Row-shaping nodes: filter, sort/dedupe, top-N, union, join."""

from typing import Any, Dict, List

from app.engine.base import InputSpec, OutputSpec, StepExecutionContext, StepOutput, StepType
from app.engine.registry import get_step_registry


def _num(value: Any) -> Any:
    if isinstance(value, (int, float)):
        return value
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _compare(left: Any, op: str, right: Any) -> bool:
    if op in ("is_null", "is_not_null"):
        return (left is None) == (op == "is_null")
    if op == "contains":
        return right is not None and str(right).lower() in str(left or "").lower()
    if op in ("in", "not_in"):
        values = right if isinstance(right, list) else [right]
        hit = left in values
        return hit if op == "in" else not hit
    ln, rn = _num(left), _num(right)
    if ln is not None and rn is not None:
        left, right = ln, rn
    try:
        if op == "eq":
            return left == right
        if op == "ne":
            return left != right
        if op == "gt":
            return left > right
        if op == "lt":
            return left < right
        if op == "gte":
            return left >= right
        if op == "lte":
            return left <= right
    except TypeError:
        return False
    raise ValueError(f"unsupported operator '{op}'")


class FilterRowsStep(StepType):
    type_id = "filter_rows"
    display_name = "Filter Rows"
    description = "Keep rows matching conditions (AND / OR)."
    icon = "filter"
    category = "process"

    input_schema = {"data": InputSpec("data", "Rows to filter")}
    output_schema = {"data": OutputSpec("data", "Filtered rows", "table")}
    config_schema = {
        "type": "object",
        "properties": {
            "logic": {"type": "string", "enum": ["AND", "OR"]},
            "conditions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "field": {"type": "string"},
                        "operator": {
                            "type": "string",
                            "enum": ["eq", "ne", "gt", "lt", "gte", "lte", "in", "not_in",
                                     "contains", "is_null", "is_not_null"],
                        },
                        "value": {},
                    },
                    "required": ["field", "operator"],
                },
            },
        },
        "required": ["conditions"],
    }

    def describe(self, config: Dict[str, Any]) -> str:
        conds = config.get("conditions") or []
        logic = config.get("logic", "AND")
        parts = [f"{c.get('field')} {c.get('operator')} {c.get('value')}" for c in conds]
        return f"Keep rows where {' ' + logic + ' '.join(parts) if parts else 'nothing is filtered'}"

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = ctx.table("data")
        conds = ctx.config.get("conditions") or []
        logic = (ctx.config.get("logic") or "AND").upper()
        if not conds:
            return {"data": StepOutput("data", "table", rows, len(rows))}

        def keep(row: Dict[str, Any]) -> bool:
            results = [_compare(row.get(c["field"]), c["operator"], c.get("value")) for c in conds]
            return all(results) if logic == "AND" else any(results)

        out = [r for r in rows if keep(r)]
        return {"data": StepOutput("data", "table", out, len(out),
                                   {"dropped": len(rows) - len(out)})}


class SortDedupeStep(StepType):
    type_id = "sort_dedupe"
    display_name = "Sort / Dedupe"
    description = "Order rows by columns and optionally drop duplicate keys."
    icon = "arrow-down-up"
    category = "process"

    input_schema = {"data": InputSpec("data", "Rows")}
    output_schema = {"data": OutputSpec("data", "Ordered rows", "table")}
    config_schema = {
        "type": "object",
        "properties": {
            "sort_by": {"type": "array", "items": {"type": "string"}},
            "direction": {"type": "string", "enum": ["asc", "desc"]},
            "dedupe_by": {"type": "array", "items": {"type": "string"}},
        },
    }

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = list(ctx.table("data"))
        sort_by = ctx.config.get("sort_by") or []
        desc = (ctx.config.get("direction") or "asc").lower() == "desc"
        for field in reversed(sort_by):
            rows.sort(key=lambda r: (_num(r.get(field)) is None, _num(r.get(field)) if _num(r.get(field)) is not None else str(r.get(field) or "")), reverse=desc)

        dedupe = ctx.config.get("dedupe_by") or []
        if dedupe:
            seen = set()
            kept = []
            for row in rows:
                key = tuple(str(row.get(f)) for f in dedupe)
                if key not in seen:
                    seen.add(key)
                    kept.append(row)
            rows = kept

        return {"data": StepOutput("data", "table", rows, len(rows))}


class TopNStep(StepType):
    type_id = "top_n"
    display_name = "Top N"
    description = "Keep the N rows with the largest (or smallest) value in a column."
    icon = "list-ordered"
    category = "process"

    input_schema = {"data": InputSpec("data", "Rows")}
    output_schema = {"data": OutputSpec("data", "Top rows", "table")}
    config_schema = {
        "type": "object",
        "properties": {
            "n": {"type": "integer"},
            "by": {"type": "string"},
            "direction": {"type": "string", "enum": ["desc", "asc"]},
        },
        "required": ["n", "by"],
    }

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        rows = list(ctx.table("data"))
        field = ctx.config["by"]
        reverse = (ctx.config.get("direction") or "desc").lower() == "desc"
        rows.sort(key=lambda r: (_num(r.get(field)) is None, _num(r.get(field)) or 0), reverse=reverse)
        n = int(ctx.config["n"])
        out = rows[:n]
        return {"data": StepOutput("data", "table", out, len(out))}


class JoinStep(StepType):
    type_id = "join"
    display_name = "Join"
    description = "Join two tables on matching keys (inner / left / right / full)."
    icon = "git-merge"
    category = "process"

    input_schema = {"left": InputSpec("left", "Primary table"), "right": InputSpec("right", "Lookup table")}
    output_schema = {"data": OutputSpec("data", "Joined rows", "table")}
    config_schema = {
        "type": "object",
        "properties": {
            "how": {"type": "string", "enum": ["inner", "left", "right", "full"]},
            "left_on": {"type": "string"},
            "right_on": {"type": "string"},
        },
        "required": ["left_on", "right_on"],
    }

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        left = ctx.table("left")
        right = ctx.table("right")
        lkey, rkey = ctx.config["left_on"], ctx.config["right_on"]
        how = ctx.config.get("how", "left")

        buckets: Dict[str, list] = {}
        for row in right:
            buckets.setdefault(str(row.get(rkey)), []).append(row)

        out: List[Dict[str, Any]] = []
        matched = set()
        for row in left:
            key = str(row.get(lkey))
            hits = buckets.get(key, [])
            if hits:
                matched.add(key)
                for hit in hits:
                    merged = dict(row)
                    for k, v in hit.items():
                        if k == rkey and k == lkey:
                            continue  # shared join key: already present
                        merged[k if k not in merged else f"{k}_right"] = v
                    out.append(merged)
            elif how in ("left", "full"):
                out.append(dict(row))

        if how in ("right", "full"):
            for row in right:
                key = str(row.get(rkey))
                if key not in matched:
                    out.append(dict(row))

        return {"data": StepOutput("data", "table", out, len(out),
                                   {"unmatched_left": len(left) - sum(1 for r in left if str(r.get(lkey)) in matched)})}


class UnionStep(StepType):
    type_id = "union"
    display_name = "Union"
    description = "Stack two tables vertically (columns reconciled by name)."
    icon = "layers"
    category = "process"

    input_schema = {"a": InputSpec("a", "First table"), "b": InputSpec("b", "Second table")}
    output_schema = {"data": OutputSpec("data", "Combined rows", "table")}
    config_schema = {"type": "object", "properties": {}}

    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        a, b = ctx.table("a"), ctx.table("b")
        columns: List[str] = []
        for row in a + b:
            for key in row:
                if key not in columns:
                    columns.append(key)
        out = [{c: row.get(c) for c in columns} for row in (a + b)]
        return {"data": StepOutput("data", "table", out, len(out))}


for _cls in (FilterRowsStep, SortDedupeStep, TopNStep, JoinStep, UnionStep):
    get_step_registry().register(_cls())
