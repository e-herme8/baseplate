"""Excel/CSV I/O — the only place that knows about openpyxl.

Reading yields list[dict] per sheet; writing takes named tables. Everything
between (filter, aggregate, pivot, formula…) works on plain Python structures,
which is why step types stay ~40 lines each and are trivially unit-testable.
"""

import csv
import io
from typing import Any, Dict, List, Tuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.engine.formula import to_excel


def _normalise(value: Any) -> Any:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped != "" else None
    return value


def read_workbook(data: bytes, filename: str = "") -> Dict[str, List[Dict[str, Any]]]:
    """Read every sheet (or the single CSV) into {sheet_name: rows}."""
    if filename.lower().endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        rows = [{k: _normalise(v) for k, v in row.items() if k is not None} for row in reader]
        return {(filename.rsplit(".", 1)[0] or "Sheet1"): rows}

    wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    sheets: Dict[str, List[Dict[str, Any]]] = {}
    for ws in wb.worksheets:
        rows_iter = ws.iter_rows(values_only=True)
        try:
            header = next(rows_iter)
        except StopIteration:
            sheets[ws.title] = []
            continue
        headers = [str(h) if h is not None else f"column_{i + 1}" for i, h in enumerate(header)]
        rows = []
        for raw in rows_iter:
            if raw is None or all(v is None for v in raw):
                continue
            rows.append({headers[i]: _normalise(raw[i]) for i in range(min(len(headers), len(raw)))})
        sheets[ws.title] = rows
    wb.close()
    return sheets


def sheet_summary(sheets: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    return [
        {
            "name": name,
            "rows": len(rows),
            "columns": list(rows[0].keys()) if rows else [],
        }
        for name, rows in sheets.items()
    ]


def _coerce_column(rows: List[Dict[str, Any]]) -> List[str]:
    seen: List[str] = []
    for row in rows[:200]:
        for key in row.keys():
            if key not in seen:
                seen.append(key)
    return seen


def write_workbook(
    tables: List[Tuple[str, List[Dict[str, Any]]]],
    title: str = "Workflow output",
    live_formulas: Dict[str, str] | None = None,
) -> bytes:
    """Write named tables to a styled workbook (bold header, freeze, autosize)."""
    wb = Workbook()
    wb.remove(wb.active)

    header_fill = PatternFill("solid", fgColor="1A2A4A")
    header_font = Font(color="FFFFFF", bold=True, size=11)

    for name, rows in tables:
        safe = (name or "Sheet")[:31].replace("/", "-").replace("\\", "-")
        ws = wb.create_sheet(safe)
        columns = _coerce_column(rows) if rows else []

        if not columns:
            ws.append(["No data"])
            continue

        ws.append(columns)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(vertical="center")

        for row in rows:
            ws.append([row.get(col) for col in columns])

        ws.freeze_panes = "A2"
        for idx, col in enumerate(columns, start=1):
            width = max(len(str(col)), *(len(str(r.get(col, "") or "")) for r in rows[:200])) if rows else len(str(col))
            ws.column_dimensions[get_column_letter(idx)].width = min(max(width + 2, 10), 46)

        # Live formulas: same columns, but derived cells are real Excel formulas
        # so the workbook recalculates when someone edits an input cell.
        if live_formulas:
            translate = {col: expr for col, expr in live_formulas.items() if col in columns}
            if translate:
                live = wb.create_sheet(f"{(name or 'Sheet')[:24]} (live)"[:31])
                live.append(columns)
                for cell in live[1]:
                    cell.fill = header_fill
                    cell.font = header_font
                for r_idx, row in enumerate(rows, start=2):
                    values = []
                    for col in columns:
                        if col in translate:
                            try:
                                values.append(to_excel(translate[col], columns, r_idx))
                            except Exception:  # noqa: BLE001 - fall back to the value
                                values.append(row.get(col))
                        else:
                            values.append(row.get(col))
                    live.append(values)
                live.freeze_panes = "A2"
                for idx, col in enumerate(columns, start=1):
                    live.column_dimensions[get_column_letter(idx)].width = min(
                        max(len(str(col)) + 2, 12), 46
                    )

    wb.properties.title = title
    wb.properties.creator = "Baseplate workflow engine"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
