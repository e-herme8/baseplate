"""A tiny, safe formula evaluator for the `formula` step.

Why not `eval()`? Because step configs come from a browser canvas. We parse with
`ast` and walk a whitelist of node types — arithmetic, comparisons and five
functions. Anything else raises, so a formula cannot import, index or call out.

Syntax: `{column}` references, numbers, + - * / ^, comparisons, and
ROUND(x, n) / ABS(x) / MIN(a, b) / MAX(a, b) / IF(cond, a, b).
"""

import ast
import re
from typing import Any, Dict

_ALLOWED_FUNCS = {"ROUND", "ABS", "MIN", "MAX", "IF", "SUM"}
_REF = re.compile(r"\{([^{}]+)\}")


class FormulaError(ValueError):
    pass


def _to_number(value: Any) -> Any:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return value
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _call(name: str, args: list) -> Any:
    if name == "ROUND":
        value, digits = _to_number(args[0]), int(_to_number(args[1]) or 0)
        return None if value is None else round(value, digits)
    if name == "ABS":
        value = _to_number(args[0])
        return None if value is None else abs(value)
    if name in ("MIN", "MAX"):
        nums = [n for n in (_to_number(a) for a in args) if n is not None]
        if not nums:
            return None
        return min(nums) if name == "MIN" else max(nums)
    if name == "SUM":
        nums = [n for n in (_to_number(a) for a in args) if n is not None]
        return sum(nums) if nums else 0
    if name == "IF":
        return args[1] if args[0] else args[2]
    raise FormulaError(f"unknown function {name}()")


def compile_formula(expression: str) -> tuple[ast.Expression, Dict[str, str]]:
    """Translate {col} refs into identifiers and parse to an AST."""
    mapping: Dict[str, str] = {}

    def swap(match: re.Match) -> str:
        column = match.group(1)
        alias = f"c{len(mapping)}"
        mapping[alias] = column
        return alias

    translated = _REF.sub(swap, expression or "")
    translated = translated.replace("^", "**")
    try:
        tree = ast.parse(translated, mode="eval")
    except SyntaxError as exc:
        raise FormulaError(f"invalid formula: {exc.msg}") from exc
    return tree, mapping


def _eval(node: ast.AST, values: Dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval(node.body, values)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return _to_number(values.get(node.id))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _to_number(_eval(node.operand, values))
        return None if inner is None else -inner
    if isinstance(node, ast.BinOp):
        left = _to_number(_eval(node.left, values))
        right = _to_number(_eval(node.right, values))
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return None if right == 0 else left / right
        if isinstance(node.op, ast.Pow):
            return left**right
        raise FormulaError("unsupported operator")
    if isinstance(node, ast.Compare):
        left = _eval(node.left, values)
        right = _eval(node.comparators[0], values)
        op = node.ops[0]
        if isinstance(op, ast.Gt):
            return left > right
        if isinstance(op, ast.Lt):
            return left < right
        if isinstance(op, ast.GtE):
            return left >= right
        if isinstance(op, ast.LtE):
            return left <= right
        if isinstance(op, (ast.Eq, ast.NotEq)):
            return left == right if isinstance(op, ast.Eq) else left != right
        raise FormulaError("unsupported comparison")
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        name = node.func.id.upper()
        if name not in _ALLOWED_FUNCS:
            raise FormulaError(f"function {name}() is not allowed")
        return _call(name, [_eval(a, values) for a in node.args])
    raise FormulaError(f"unsupported expression element: {type(node).__name__}")


def evaluate(expression: str, row: Dict[str, Any]) -> Any:
    tree, mapping = compile_formula(expression)
    values = {alias: row.get(column) for alias, column in mapping.items()}
    return _eval(tree, values)
