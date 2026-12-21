"""Excel Flow tool — the REST surface for the node canvas.

The platform supplies auth, RBAC, audit and the /api/tools/excel-flow prefix
from manifest.json. Nothing in this file does any of that.
"""

import os
import re
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.deps import get_current_user
from app.engine.executor import WorkflowExecutor
from app.engine.excel_io import read_workbook, sheet_summary, write_workbook
from app.engine.models import Step, StepEdge, StepOutputRow, Workpaper
from app.engine.registry import get_step_registry
from app.engine.resolver import CycleError, topological_sort
from app.infrastructure.database import get_db

from .demo import create_demo_workpaper, ensure_sample_file, sample_workbook_bytes

router = APIRouter()

FILES_DIR = getattr(settings, "FILES_DIR", "data/uploads")


def _files_dir() -> str:
    os.makedirs(FILES_DIR, exist_ok=True)
    return FILES_DIR


# ── schemas ──────────────────────────────────────────────────────────────────
class WorkpaperIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""


class WorkpaperOut(BaseModel):
    id: str
    name: str
    description: str
    status: str
    owner: str
    steps: List[dict]
    edges: List[dict]


class StepIn(BaseModel):
    step_type: str
    name: str = ""
    config: Dict[str, Any] = Field(default_factory=dict)
    position_x: float = 0.0
    position_y: float = 0.0


class StepPatch(BaseModel):
    name: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    position_x: Optional[float] = None
    position_y: Optional[float] = None


class EdgeIn(BaseModel):
    source_step_id: str
    target_step_id: str
    output_key: str = "default"
    input_key: str = "default"


def _step_dict(step: Step) -> dict:
    return {
        "id": str(step.id),
        "step_type": step.step_type,
        "name": step.name,
        "config": step.config or {},
        "position_x": step.position_x,
        "position_y": step.position_y,
        "status": step.status,
    }


def _edge_dict(edge: StepEdge) -> dict:
    return {
        "id": str(edge.id),
        "source_step_id": str(edge.source_step_id),
        "target_step_id": str(edge.target_step_id),
        "output_key": edge.output_key,
        "input_key": edge.input_key,
    }


async def _get_wp(db: AsyncSession, wp_id: str) -> Workpaper:
    try:
        uid = uuid.UUID(wp_id)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid workpaper id")
    result = await db.execute(select(Workpaper).where(Workpaper.id == uid))
    wp = result.scalar_one_or_none()
    if wp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "workflow not found")
    return wp


async def _get_step(db: AsyncSession, wp: Workpaper, step_id: str) -> Step:
    try:
        uid = uuid.UUID(step_id)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid step id")
    result = await db.execute(select(Step).where(Step.id == uid, Step.workpaper_id == wp.id))
    step = result.scalar_one_or_none()
    if step is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "step not found")
    return step


# ── catalog ──────────────────────────────────────────────────────────────────
@router.get("/step-types")
async def step_types():
    return {"data": get_step_registry().catalog()}


# ── workpapers ───────────────────────────────────────────────────────────────
@router.get("/workpapers")
async def list_workpapers(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Workpaper).order_by(Workpaper.created_at.desc()))
    items = []
    for wp in result.scalars().all():
        items.append({
            "id": str(wp.id),
            "name": wp.name,
            "description": wp.description,
            "status": wp.status,
            "owner": wp.owner,
            "step_count": len(wp.steps),
            "updated_at": wp.updated_at.isoformat() if wp.updated_at else None,
        })
    return {"data": items}


@router.post("/workpapers", status_code=status.HTTP_201_CREATED)
async def create_workpaper(
    body: WorkpaperIn,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    wp = Workpaper(name=body.name, description=body.description, owner=user["username"])
    db.add(wp)
    await db.flush()
    return {"data": {"id": str(wp.id), "name": wp.name, "status": wp.status}}


@router.get("/workpapers/{wp_id}")
async def get_workpaper(wp_id: str, db: AsyncSession = Depends(get_db)):
    wp = await _get_wp(db, wp_id)
    return {"data": WorkpaperOut(
        id=str(wp.id), name=wp.name, description=wp.description, status=wp.status,
        owner=wp.owner,
        steps=[_step_dict(s) for s in sorted(wp.steps, key=lambda s: s.position_x)],
        edges=[_edge_dict(e) for e in wp.edges],
    ).model_dump()}


@router.delete("/workpapers/{wp_id}")
async def delete_workpaper(wp_id: str, db: AsyncSession = Depends(get_db)):
    wp = await _get_wp(db, wp_id)
    await db.delete(wp)
    return {"data": {"deleted": wp_id}}


# ── nodes ────────────────────────────────────────────────────────────────────
@router.post("/workpapers/{wp_id}/steps", status_code=status.HTTP_201_CREATED)
async def add_step(wp_id: str, body: StepIn, db: AsyncSession = Depends(get_db)):
    wp = await _get_wp(db, wp_id)
    spec = get_step_registry().get(body.step_type)
    if spec is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"unknown step type '{body.step_type}'")

    errors = spec.validate_config(body.config)
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "; ".join(errors))

    step = Step(
        workpaper_id=wp.id,
        step_type=body.step_type,
        name=body.name or spec.display_name,
        config=body.config,
        position_x=body.position_x,
        position_y=body.position_y,
        status="pending",
    )
    db.add(step)
    await db.flush()
    return {"data": _step_dict(step)}


@router.patch("/workpapers/{wp_id}/steps/{step_id}")
async def patch_step(
    wp_id: str, step_id: str, body: StepPatch, db: AsyncSession = Depends(get_db)
):
    wp = await _get_wp(db, wp_id)
    step = await _get_step(db, wp, step_id)

    if body.config is not None:
        spec = get_step_registry().get(step.step_type)
        errors = spec.validate_config(body.config) if spec else []
        if errors:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "; ".join(errors))
        step.config = body.config
        step.status = "stale"

    if body.name is not None:
        step.name = body.name
    if body.position_x is not None:
        step.position_x = body.position_x
    if body.position_y is not None:
        step.position_y = body.position_y

    # Editing a node invalidates everything downstream of it.
    executor = WorkflowExecutor(db)
    steps, edges = await executor.load(wp)
    touched = await executor.mark_downstream_stale(step, steps, edges)
    await db.flush()
    return {"data": {"step": _step_dict(step), "stale_downstream": touched}}


@router.delete("/workpapers/{wp_id}/steps/{step_id}")
async def delete_step(wp_id: str, step_id: str, db: AsyncSession = Depends(get_db)):
    wp = await _get_wp(db, wp_id)
    step = await _get_step(db, wp, step_id)
    await db.delete(step)
    return {"data": {"deleted": step_id}}


# ── edges ────────────────────────────────────────────────────────────────────
@router.post("/workpapers/{wp_id}/edges", status_code=status.HTTP_201_CREATED)
async def add_edge(wp_id: str, body: EdgeIn, db: AsyncSession = Depends(get_db)):
    wp = await _get_wp(db, wp_id)
    try:
        source = uuid.UUID(body.source_step_id)
        target = uuid.UUID(body.target_step_id)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid step id")

    if source == target:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "a node cannot feed itself")

    existing = [(_edge_dict(e)) for e in wp.edges]
    candidate = existing + [{
        "source_step_id": str(source), "target_step_id": str(target),
    }]
    try:
        # Dedupe ids: topological_sort compares len(result) to len(step_ids), so
        # a duplicated id would look like an unsortable (cyclic) graph.
        node_ids = list(dict.fromkeys(
            [str(s.id) for s in wp.steps] + [str(source), str(target)]
        ))
        topological_sort([{"id": sid} for sid in node_ids], candidate)
    except CycleError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "that edge would create a cycle")

    edge = StepEdge(
        workpaper_id=wp.id,
        source_step_id=source,
        target_step_id=target,
        output_key=body.output_key,
        input_key=body.input_key,
    )
    db.add(edge)
    await db.flush()
    return {"data": _edge_dict(edge)}


@router.delete("/workpapers/{wp_id}/edges/{edge_id}")
async def delete_edge(wp_id: str, edge_id: str, db: AsyncSession = Depends(get_db)):
    wp = await _get_wp(db, wp_id)
    try:
        uid = uuid.UUID(edge_id)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid edge id")
    result = await db.execute(select(StepEdge).where(StepEdge.id == uid, StepEdge.workpaper_id == wp.id))
    edge = result.scalar_one_or_none()
    if edge is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "edge not found")
    await db.delete(edge)
    return {"data": {"deleted": edge_id}}


# ── execution ────────────────────────────────────────────────────────────────
@router.post("/workpapers/{wp_id}/run")
async def run_workpaper(
    wp_id: str,
    force: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    wp = await _get_wp(db, wp_id)
    executor = WorkflowExecutor(db, user_id=user["id"])
    try:
        result = await executor.run_workpaper(wp, force=force)
    except CycleError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    return {"data": result}


@router.post("/workpapers/{wp_id}/steps/{step_id}/run")
async def run_single_step(
    wp_id: str, step_id: str, force: bool = Query(default=True),
    db: AsyncSession = Depends(get_db), user: dict = Depends(get_current_user),
):
    wp = await _get_wp(db, wp_id)
    step = await _get_step(db, wp, step_id)
    executor = WorkflowExecutor(db, user_id=user["id"])
    steps, edges = await executor.load(wp)
    try:
        result = await executor.run_step(step, steps, edges, force=force)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    return {"data": result}


def _infer_column_type(values: List[Any]) -> str:
    """Classify a column so the grid can align numbers and right-size cells."""
    sample = [v for v in values if v not in (None, "")][:200]
    if not sample:
        return "empty"

    def is_number(v: Any) -> bool:
        if isinstance(v, bool):
            return False
        if isinstance(v, (int, float)):
            return True
        try:
            float(str(v).replace(",", ""))
            return True
        except (TypeError, ValueError):
            return False

    if all(is_number(v) for v in sample):
        return "number"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in sample):
        return "number"
    text = [str(v) for v in sample]
    if all(re.fullmatch(r"\d{4}-\d{2}-\d{2}([ T].*)?", t) for t in text):
        return "date"
    if all(re.fullmatch(r"[-+]?\d{1,3}(,\d{3})*(\.\d+)?%?", t) or _looks_numeric(t) for t in text):
        return "number"
    return "text"


def _looks_numeric(text: str) -> bool:
    try:
        float(text.replace(",", "").rstrip("%"))
        return True
    except ValueError:
        return False


@router.get("/workpapers/{wp_id}/steps/{step_id}/output")
async def step_output(
    wp_id: str,
    step_id: str,
    output_key: Optional[str] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
):
    """One node's output, paginated and typed for a spreadsheet-style preview.

    Returns every output port the step produced (validate emits `data` + `report`,
    for instance) so the UI can tab between them, plus per-column types so the
    grid can right-align numbers and size date columns.
    """
    wp = await _get_wp(db, wp_id)
    step = await _get_step(db, wp, step_id)

    result = await db.execute(
        select(StepOutputRow)
        .where(StepOutputRow.step_id == step.id)
        .order_by(StepOutputRow.created_at.desc())
    )
    rows = result.scalars().all()
    if not rows:
        return {"data": {"status": step.status, "outputs": [], "rows": [], "columns": [],
                         "offset": 0, "total": 0, "active_key": None}}

    ports = []
    seen = set()
    for row in rows:
        if row.output_key in seen:
            continue
        seen.add(row.output_key)
        ports.append({"key": row.output_key, "type": row.data_type, "rows": row.row_count})

    active_key = output_key or ports[0]["key"]
    active = next((r for r in rows if r.output_key == active_key), rows[0])

    payload = active.data if isinstance(active.data, list) else []
    columns = list(payload[0].keys()) if payload and isinstance(payload[0], dict) else []
    column_meta = [
        {"name": name, "type": _infer_column_type([r.get(name) for r in payload[:200]])}
        for name in columns
    ]

    return {"data": {
        "status": step.status,
        "active_key": active_key,
        "data_type": active.data_type,
        "non_tabular": active.data if active.data_type in ("file_ref", "scalar") else None,
        "total": len(payload),
        "offset": offset,
        "limit": limit,
        "columns": columns,
        "column_meta": column_meta,
        "rows": payload[offset: offset + limit],
        "outputs": ports,
    }}


# ── files ────────────────────────────────────────────────────────────────────
@router.get("/workpapers/{wp_id}/workbook")
async def workbook_view(
    wp_id: str,
    file_ref: Optional[str] = Query(default=None),
    sheet: Optional[str] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
):
    """All sheets of a workbook, one tab at a time — for multi-sheet workbooks.

    Cross-sheet flows are the normal case (Sales + Targets + Products), so the
    preview shows the source workbook as a workbook, not as one node's output.
    """
    wp = await _get_wp(db, wp_id)

    ref = file_ref
    if not ref:
        for step in sorted(wp.steps, key=lambda s: (s.position_y, s.position_x)):
            if step.step_type == "load_excel" and (step.config or {}).get("file_ref"):
                ref = step.config["file_ref"]
                break
    if not ref:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no workbook referenced by this flow")

    path = ref if os.path.isabs(ref) else os.path.join(_files_dir(), os.path.basename(ref))
    if not os.path.exists(path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"workbook not found: {ref}")

    with open(path, "rb") as fh:
        sheets = read_workbook(fh.read(), os.path.basename(path))

    names = list(sheets.keys())
    active = sheet if sheet in sheets else names[0]
    rows = sheets.get(active, [])
    columns = list(rows[0].keys()) if rows else []

    return {"data": {
        "file_ref": os.path.basename(path),
        "sheets": [
            {"name": name, "rows": len(data), "columns": list(data[0].keys()) if data else []}
            for name, data in sheets.items()
        ],
        "active": active,
        "total": len(rows),
        "offset": offset,
        "limit": limit,
        "columns": columns,
        "column_meta": [
            {"name": name, "type": _infer_column_type([r.get(name) for r in rows[:200]])}
            for name in columns
        ],
        "rows": rows[offset: offset + limit],
    }}

@router.post("/workpapers/{wp_id}/upload")
async def upload_workbook(
    wp_id: str, file: UploadFile = File(...), db: AsyncSession = Depends(get_db)
):
    wp = await _get_wp(db, wp_id)
    filename = os.path.basename(file.filename or "upload.xlsx")
    if not filename.lower().endswith((".xlsx", ".xlsm", ".csv")):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "only .xlsx, .xlsm or .csv")

    data = await file.read()
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "max 25 MB")

    try:
        sheets = read_workbook(data, filename)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"could not read workbook: {exc}")

    stored = f"{wp.id.hex[:8]}-{filename}"
    path = os.path.join(_files_dir(), stored)
    with open(path, "wb") as fh:
        fh.write(data)

    return {"data": {
        "file_ref": stored,
        "filename": filename,
        "bytes": len(data),
        "sheets": sheet_summary(sheets),
    }}


@router.get("/workpapers/{wp_id}/export")
async def export_workpaper(
    wp_id: str, step_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    wp = await _get_wp(db, wp_id)

    query = select(StepOutputRow).join(Step, Step.id == StepOutputRow.step_id).where(
        Step.workpaper_id == wp.id
    ).order_by(StepOutputRow.created_at.desc())
    rows = (await db.execute(query)).scalars().all()
    if not rows:
        raise HTTPException(status.HTTP_409_CONFLICT, "run the workflow first")

    if step_id:
        step = await _get_step(db, wp, step_id)
        candidates = [r for r in rows if str(r.step_id) == str(step.id)]
    else:
        candidates = rows

    table = next(
        (r for r in candidates if r.data_type == "table" and isinstance(r.data, list) and r.data),
        None,
    )
    if table is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "no tabular output to export")

    live = (table.meta or {}).get("derived_columns") or None
    data = write_workbook([("Results", table.data)], title=wp.name, live_formulas=live)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{wp.name.replace(" ", "-").lower()}.xlsx"'},
    )


# ── demo ─────────────────────────────────────────────────────────────────────
@router.post("/demo", status_code=status.HTTP_201_CREATED)
async def create_demo(
    db: AsyncSession = Depends(get_db), user: dict = Depends(get_current_user)
):
    from .demo import DEMO_DAG

    wp = await create_demo_workpaper(db, _files_dir(), user["username"])
    return {"data": {"id": str(wp.id), "name": wp.name, "steps": len(DEMO_DAG)}}


@router.get("/demo/workbook")
async def demo_workbook():
    """Serve the demo xlsx so it can be downloaded and inspected in Excel."""
    path = ensure_sample_file(_files_dir())
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename="baseplate-demo-sales.xlsx",
    )
