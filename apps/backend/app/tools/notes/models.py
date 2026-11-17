"""Notes tool model.

On Postgres this table lives in schema "notes" — the tool's own namespace, so it
cannot join against another tool's tables by accident. On SQLite (dev default)
the schema concept disappears and the table is flat; settings.tool_schema() is
the single place that knows the difference.
"""

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.config import settings
from app.infrastructure.database import Base, TimestampMixin


class Note(TimestampMixin, Base):
    __tablename__ = "notes"
    __table_args__ = (
        {"schema": settings.tool_schema("notes")} if settings.use_postgres else {}
    )

    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    owner: Mapped[str] = mapped_column(String(64), default="")
