"""Additive schema sync for local development.

`Base.metadata.create_all()` creates missing *tables* but never alters existing
ones — so adding a column to a model breaks every dev database that predates the
change (the classic `no such column: wp_step_outputs.meta`).

This module closes that gap for additive changes only:
  * it adds columns the model declares but the database lacks;
  * it never drops, renames or retypes anything (that is Alembic's job).

It exists so a `git pull` never requires deleting your data. Production should
still use Alembic — see docs/PRODUCTION_NOTES.md.
"""

from typing import List

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.infrastructure.logging import get_logger

logger = get_logger(__name__)


def _sql_type(column, dialect) -> str:
    """Render the column's type for this dialect (JSON -> JSON, str -> VARCHAR(n))."""
    try:
        return column.type.compile(dialect=dialect)
    except Exception:  # noqa: BLE001 - fall back to a permissive type
        return "TEXT"


def _qualified(schema: str | None, table: str) -> str:
    return f"{schema}.{table}" if schema else table


async def sync_additive_columns(engine: AsyncEngine) -> List[str]:
    """ADD COLUMN for every model column missing from the database.

    Returns the list of statements applied (empty = schema already current).
    """
    from app.infrastructure.database import Base

    applied: List[str] = []

    def _plan(sync_conn) -> List[str]:
        inspector = inspect(sync_conn)
        dialect = sync_conn.dialect
        statements: List[str] = []

        for table in Base.metadata.sorted_tables:
            schema = table.schema
            if not inspector.has_table(table.name, schema=schema):
                continue  # create_all will make it

            existing = {col["name"] for col in inspector.get_columns(table.name, schema=schema)}
            for column in table.columns:
                if column.name in existing:
                    continue
                ddl = (
                    f"ALTER TABLE {_qualified(schema, table.name)} "
                    f"ADD COLUMN {column.name} {_sql_type(column, dialect)}"
                )
                statements.append(ddl)
        return statements

    async with engine.begin() as conn:
        statements = await conn.run_sync(_plan)
        for ddl in statements:
            logger.warning("applying additive migration", extra={"sql": ddl})
            await conn.execute(text(ddl))
            applied.append(ddl)

    if applied:
        logger.info("schema synced with additive columns", extra={"count": len(applied)})
    return applied
