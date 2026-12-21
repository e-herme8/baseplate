"""Regression test for the `no such column: wp_step_outputs.meta` class of bug.

Adding a column to a model must never require deleting a developer's database.
`create_all()` cannot alter existing tables, so `sync_additive_columns()` fills
that gap — and this test pins the behaviour.
"""

import sqlite3
import tempfile
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

import app.engine.models  # noqa: F401 - register engine tables on Base.metadata
from app.infrastructure.database import Base
from app.infrastructure.db_migrate import sync_additive_columns


@pytest.mark.asyncio
async def test_additive_column_is_restored_on_old_database():
    db_path = Path(tempfile.mkdtemp()) / "old.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    # 1. schema as it exists today
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # 2. simulate a database created before `meta` was added to the model
    raw = sqlite3.connect(db_path)
    raw.execute("ALTER TABLE wp_step_outputs DROP COLUMN meta")
    raw.commit()
    columns = [row[1] for row in raw.execute("PRAGMA table_info(wp_step_outputs)")]
    assert "meta" not in columns
    with pytest.raises(sqlite3.OperationalError):
        raw.execute("SELECT meta FROM wp_step_outputs")
    raw.close()

    # 3. startup runs the additive sync
    applied = await sync_additive_columns(engine)
    assert any("wp_step_outputs" in statement and "meta" in statement for statement in applied)

    columns = [row[1] for row in sqlite3.connect(db_path).execute("PRAGMA table_info(wp_step_outputs)")]
    assert "meta" in columns

    # 4. idempotent: a second run must be a no-op
    assert await sync_additive_columns(engine) == []

    await engine.dispose()


@pytest.mark.asyncio
async def test_sync_does_not_touch_current_schema():
    db_path = Path(tempfile.mkdtemp()) / "fresh.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    assert await sync_additive_columns(engine) == []
    await engine.dispose()
