"""Workflow persistence — workpaper (DAG container), steps, edges, outputs, runs.

Mirrors the Launchpad workpaper schema, trimmed to what the engine needs:
no tenancy, no approvals, no edit-overlay. Every step keeps its config, status
and a checksum of its last successful run so unchanged branches are skipped.
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import settings
from app.infrastructure.database import Base, utcnow

SCHEMA = settings.tool_schema("workflow") if settings.use_postgres else None
TABLE_ARGS = {"schema": SCHEMA} if SCHEMA else {}


class Workpaper(Base):
    __tablename__ = "wp_workpapers"
    __table_args__ = TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="draft")  # draft|running|completed|error
    owner: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    steps: Mapped[list["Step"]] = relationship(
        back_populates="workpaper", cascade="all, delete-orphan", lazy="selectin"
    )
    edges: Mapped[list["StepEdge"]] = relationship(
        back_populates="workpaper", cascade="all, delete-orphan", lazy="selectin"
    )


class Step(Base):
    __tablename__ = "wp_steps"
    __table_args__ = TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workpaper_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey(f"{SCHEMA + '.' if SCHEMA else ''}wp_workpapers.id", ondelete="CASCADE")
    )
    step_type: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    position_x: Mapped[float] = mapped_column(Float, default=0.0)
    position_y: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(24), default="pending")  # pending|done|stale|error
    config_checksum: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    workpaper: Mapped[Workpaper] = relationship(back_populates="steps")
    outputs: Mapped[list["StepOutputRow"]] = relationship(
        back_populates="step", cascade="all, delete-orphan", lazy="selectin"
    )


class StepEdge(Base):
    __tablename__ = "wp_step_edges"
    __table_args__ = TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workpaper_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey(f"{SCHEMA + '.' if SCHEMA else ''}wp_workpapers.id", ondelete="CASCADE")
    )
    source_step_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey(f"{SCHEMA + '.' if SCHEMA else ''}wp_steps.id", ondelete="CASCADE"))
    target_step_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey(f"{SCHEMA + '.' if SCHEMA else ''}wp_steps.id", ondelete="CASCADE"))
    output_key: Mapped[str] = mapped_column(String(64), default="default")
    input_key: Mapped[str] = mapped_column(String(64), default="default")

    workpaper: Mapped[Workpaper] = relationship(back_populates="edges")


class StepOutputRow(Base):
    __tablename__ = "wp_step_outputs"
    __table_args__ = TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    step_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey(f"{SCHEMA + '.' if SCHEMA else ''}wp_steps.id", ondelete="CASCADE"))
    output_key: Mapped[str] = mapped_column(String(64), default="default")
    data_type: Mapped[str] = mapped_column(String(24), default="table")
    data: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    checksum: Mapped[str] = mapped_column(String(64), default="")
    # Lineage: which columns were computed from a formula, and how. Lets the
    # exporter write live Excel formulas instead of dead values.
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    step: Mapped[Step] = relationship(back_populates="outputs")


class StepExecution(Base):
    __tablename__ = "wp_step_executions"
    __table_args__ = TABLE_ARGS

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    step_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey(f"{SCHEMA + '.' if SCHEMA else ''}wp_steps.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(24), default="running")  # running|completed|failed|skipped
    config_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    input_signature: Mapped[str] = mapped_column(String(64), default="")
    rows_out: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
