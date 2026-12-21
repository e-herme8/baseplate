"""Database: async engine, session dependency, base model, dev seeding.

SQLite by default (zero-friction boot); set DATABASE_URL to a postgres+asyncpg
DSN to enable schema-per-tool. Tool tables live in their own schema there.
"""

import hashlib
import os
import secrets
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import settings
from app.infrastructure.logging import get_logger

logger = get_logger(__name__)


class Base(DeclarativeBase):
    """Every model inherits id / created_at / updated_at / soft-delete."""


class TimestampMixin:
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class User(TimestampMixin, Base):
    """Platform user. roles + permissions are the two things RBAC reads."""

    __tablename__ = "users"
    __table_args__ = {"schema": "core"} if settings.use_postgres else {}

    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    roles: Mapped[list] = mapped_column(JSON, default=list)
    permissions: Mapped[list] = mapped_column(JSON, default=list)


engine = create_async_engine(settings.DATABASE_URL, echo=False, future=True)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ── password hashing (stdlib pbkdf2 — no extra dependency) ───────────────────
def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    salt, digest = stored.split("$", 1)
    return hash_password(password, salt).endswith(digest)


DEMO_USERS = [
    {
        "username": "admin",
        "password": "admin",
        "roles": ["superadmin"],
        "permissions": ["*"],
    },
    {
        "username": "analyst",
        "password": "analyst",
        "roles": ["member"],
        "permissions": [
            "hello-world:read",
            "notes:read",
            "notes:write",
            "excel-flow:read",
            "excel-flow:write",
        ],
    },
    {
        "username": "viewer",
        "password": "viewer",
        "roles": ["member"],
        "permissions": ["hello-world:read"],
    },
]


async def init_db() -> None:
    """Create schemas/tables and seed demo users. Dev convenience only —
    in production use Alembic (see docs/PRODUCTION_NOTES.md).

    Tools own their models. The shell imports every <tool>/models.py before
    create_all so Base.metadata is complete without the shell knowing any tool.
    """
    import importlib
    from pathlib import Path

    import app.engine.models  # noqa: F401 - engine tables must exist before create_all

    tools_dir = Path(__file__).resolve().parent.parent / "tools"
    for tool_dir in sorted(p for p in tools_dir.iterdir() if p.is_dir()):
        if (tool_dir / "models.py").exists():
            importlib.import_module(f"app.tools.{tool_dir.name}.models")

    if settings.use_postgres:
        from sqlalchemy import text

        async with engine.begin() as conn:
            await conn.execute(text("CREATE SCHEMA IF NOT EXISTS core"))
            for tool_dir in sorted(p for p in tools_dir.iterdir() if p.is_dir()):
                schema = settings.tool_schema(tool_dir.name)
                if schema:
                    await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # create_all() never alters an existing table, so a model that gained a
    # column would break every pre-existing dev database. Additive columns get
    # patched in here (drops/renames still belong to Alembic).
    from app.infrastructure.db_migrate import sync_additive_columns

    applied = await sync_additive_columns(engine)
    if applied:
        logger.warning("dev schema upgraded", extra={"statements": applied})

    from sqlalchemy import select

    async with AsyncSessionLocal() as session:
        for spec in DEMO_USERS:
            exists = await session.execute(select(User).where(User.username == spec["username"]))
            if exists.scalar_one_or_none():
                continue
            session.add(
                User(
                    username=spec["username"],
                    password_hash=hash_password(spec["password"]),
                    roles=spec["roles"],
                    permissions=spec["permissions"],
                )
            )
        await session.commit()


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


os.makedirs("data", exist_ok=True)