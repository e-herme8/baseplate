"""DAG executor — runs steps in topological order, caching unchanged branches.

Three behaviours carried over from the Launchpad engine, because they are what
make an incremental workflow usable rather than a batch script:

  1. **Skip unchanged** — a step re-runs only if its config or any upstream
     output checksum changed. Editing one node does not re-run the DAG.
  2. **Cascade staleness** — touching a step marks every downstream step stale.
  3. **Named ports** — edges bind (output_key → input_key), so a step with two
     inputs (e.g. join) can be wired from two different upstream nodes.
"""

import hashlib
import json
import time
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.base import StepExecutionContext, StepOutput
from app.engine.models import Step, StepEdge, StepExecution, StepOutputRow, Workpaper
from app.engine.registry import get_step_registry
from app.engine.resolver import CycleError, get_downstream_steps, topological_sort
from app.infrastructure.logging import get_logger

logger = get_logger(__name__)


def checksum(data: Any) -> str:
    try:
        serialised = json.dumps(data, sort_keys=True, default=str)
    except (TypeError, ValueError):
        serialised = str(data)
    return hashlib.sha256(serialised.encode()).hexdigest()


class WorkflowExecutor:
    def __init__(self, session: AsyncSession, user_id: Optional[int] = None) -> None:
        self.session = session
        self.user_id = user_id

    # ── DAG loading ──────────────────────────────────────────────────────────
    async def load(self, workpaper: Workpaper) -> Tuple[List[Step], List[StepEdge]]:
        steps = (await self.session.execute(
            select(Step).where(Step.workpaper_id == workpaper.id)
        )).scalars().all()
        edges = (await self.session.execute(
            select(StepEdge).where(StepEdge.workpaper_id == workpaper.id)
        )).scalars().all()
        return list(steps), list(edges)

    async def _latest_output(self, step_id: UUID, output_key: str) -> Optional[StepOutputRow]:
        rows = (await self.session.execute(
            select(StepOutputRow)
            .where(StepOutputRow.step_id == step_id)
            .order_by(StepOutputRow.created_at.desc())
        )).scalars().all()
        for row in rows:
            if row.output_key == output_key:
                return row

        # Canvas edges carry the generic 'default' handle. When the upstream step
        # exposes several ports, prefer "data" (the canonical pass-through port)
        # over whichever row happened to be written last — otherwise a validate
        # step can hand its *report* downstream instead of its data.
        for row in rows:
            if row.output_key == "data":
                return row
        return rows[0] if rows else None

    async def _gather_inputs(
        self, step: Step, steps: List[Step], edges: List[StepEdge]
    ) -> Dict[str, List[StepOutput]]:
        by_id = {s.id: s for s in steps}
        inputs: Dict[str, List[StepOutput]] = {}
        for edge in edges:
            if edge.target_step_id != step.id:
                continue
            source = by_id.get(edge.source_step_id)
            out_key = edge.output_key or "default"
            # Resolve a generic handle to the source's only declared output.
            if out_key == "default" and source:
                spec = get_step_registry().get(source.step_type)
                if spec and len(spec.output_schema) == 1:
                    out_key = next(iter(spec.output_schema))

            row = await self._latest_output(edge.source_step_id, out_key)
            if row is None:
                raise ValueError(f"upstream step '{source.name if source else edge.source_step_id}' has no output yet")

            key = edge.input_key or "default"
            if key == "default":
                spec = get_step_registry().get(step.step_type)
                if spec and len(spec.input_schema) == 1:
                    key = next(iter(spec.input_schema))

            inputs.setdefault(key, []).append(
                StepOutput(
                    output_key=row.output_key,
                    data_type=row.data_type,
                    data=row.data,
                    row_count=row.row_count,
                    metadata={**(row.meta or {}), "checksum": row.checksum},
                )
            )
        return inputs

    # ── execution ────────────────────────────────────────────────────────────
    async def run_step(
        self, step: Step, steps: List[Step], edges: List[StepEdge], force: bool = False
    ) -> Dict[str, Any]:
        spec = get_step_registry().get(step.step_type)
        if spec is None:
            raise ValueError(f"unknown step type '{step.step_type}'")

        inputs = await self._gather_inputs(step, steps, edges)
        signature = checksum(
            {
                "config": step.config,
                "inputs": sorted(
                    (k, [o.metadata.get("checksum") for o in outs]) for k, outs in inputs.items()
                ),
            }
        )

        if not force and step.config_checksum == signature and step.status == "done":
            await self._record(step, "skipped", signature, 0, 0, None)
            return {"step_id": str(step.id), "status": "skipped"}

        ctx = StepExecutionContext(
            workpaper_id=step.workpaper_id,
            step_id=step.id,
            config=step.config or {},
            inputs=inputs,
            user_id=self.user_id,
        )

        started = time.perf_counter()
        try:
            outputs = await spec.execute(ctx)
        except Exception as exc:  # noqa: BLE001
            step.status = "error"
            await self._record(step, "failed", signature, 0,
                               int((time.perf_counter() - started) * 1000), str(exc))
            raise

        duration = int((time.perf_counter() - started) * 1000)
        total_rows = 0
        for key, out in outputs.items():
            digest = checksum(out.data)
            self.session.add(
                StepOutputRow(
                    step_id=step.id,
                    output_key=key,
                    data_type=out.data_type,
                    data=out.data,
                    row_count=out.row_count,
                    checksum=digest,
                    meta=out.metadata,
                )
            )
            total_rows = max(total_rows, out.row_count)

        step.status = "done"
        step.config_checksum = signature
        await self._record(step, "completed", signature, total_rows, duration, None)
        return {"step_id": str(step.id), "status": "done", "rows": total_rows, "ms": duration}

    async def _record(
        self, step: Step, status: str, signature: str,
        rows_out: int, duration_ms: int, error: Optional[str],
    ) -> None:
        self.session.add(
            StepExecution(
                step_id=step.id,
                status=status,
                config_snapshot=step.config or {},
                input_signature=signature,
                rows_out=rows_out,
                duration_ms=duration_ms,
                error=error,
            )
        )

    async def run_workpaper(self, workpaper: Workpaper, force: bool = False) -> Dict[str, Any]:
        steps, edges = await self.load(workpaper)
        if not steps:
            return {"status": "empty", "results": []}

        order = topological_sort(
            [{"id": str(s.id)} for s in steps],
            [{"source_step_id": str(e.source_step_id), "target_step_id": str(e.target_step_id)} for e in edges],
        )

        workpaper.status = "running"
        await self.session.flush()

        by_id = {s.id: s for s in steps}
        results: List[Dict[str, Any]] = []

        for step_id in order:
            step = by_id[step_id]
            try:
                results.append(await self.run_step(step, steps, edges, force=force))
            except CycleError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.error("step failed", extra={"step": step.name, "error": str(exc)})
                workpaper.status = "error"
                results.append({"step_id": str(step.id), "status": "error", "error": str(exc)})
                # downstream steps go back to pending — they cannot run
                for downstream in get_downstream_steps(
                    step_id, steps,
                    [{"source_step_id": str(e.source_step_id), "target_step_id": str(e.target_step_id)} for e in edges],
                ):
                    if downstream in by_id:
                        by_id[downstream].status = "pending"
                break

        if workpaper.status != "error":
            workpaper.status = "completed"

        await self.session.flush()
        return {
            "status": workpaper.status,
            "ran": sum(1 for r in results if r["status"] == "done"),
            "skipped": sum(1 for r in results if r["status"] == "skipped"),
            "results": results,
        }

    async def mark_downstream_stale(self, step: Step, steps: List[Step], edges: List[StepEdge]) -> List[str]:
        ids = get_downstream_steps(
            step.id, steps,
            [{"source_step_id": str(e.source_step_id), "target_step_id": str(e.target_step_id)} for e in edges],
        )
        by_id = {s.id: s for s in steps}
        touched = []
        for sid in ids:
            target = by_id.get(sid)
            if target:
                target.status = "stale"
                target.config_checksum = ""
                touched.append(str(sid))
        return touched
