"""Health endpoint — deliberately cheap and dependency-aware.

Orchestrators (App Service, k8s, ECS) restart on this. It must not require auth
and must not do heavy work.
"""

from fastapi import APIRouter
from sqlalchemy import text

from app.infrastructure.database import engine

router = APIRouter()


@router.get("/health")
async def health():
    db_ok = True
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok}
