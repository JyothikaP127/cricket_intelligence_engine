"""Automatic Cricsheet update history and the audit trail of changed source files.

``data_update_runs``: one row per update check (scheduled or manual), with the archive versions
seen, what was imported, reconciliation results and any error. The latest rows answer "when was
the data last updated?".

``source_match_changes``: Cricsheet occasionally revises a match file that is already imported.
Such a file is never applied automatically: the difference is recorded here (one row per new
file version) and stays ``pending`` until an administrator applies or dismisses it.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

UPDATE_TRIGGERS = ("schedule", "manual")
UPDATE_STATUSES = (
    "running",
    "no_changes",  # every archive unchanged (nothing downloaded or imported)
    "succeeded",
    "completed_with_warnings",  # e.g. rejected matches, held source changes, similarity stale
    "failed",  # nothing was committed by the import step
    "abandoned",  # the process stopped without finishing (found by a later run)
)
CHANGE_STATUSES = ("pending", "applied", "dismissed", "superseded")


class DataUpdateRun(Base):
    __tablename__ = "data_update_runs"
    __table_args__ = (
        CheckConstraint(f"trigger IN {UPDATE_TRIGGERS}", name="trigger_valid"),
        CheckConstraint(f"status IN {UPDATE_STATUSES}", name="status_valid"),
        Index("ix_data_update_runs_started_at", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    trigger: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(32), server_default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    formats: Mapped[list[str]] = mapped_column(ARRAY(String(8)))
    # Per source file: url, status, bytes, sha256, last_modified, etag.
    sources: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    matches_new: Mapped[int] = mapped_column(server_default="0")  # imported by this run
    matches_changed: Mapped[int] = mapped_column(server_default="0")  # held for a decision
    matches_skipped: Mapped[int] = mapped_column(server_default="0")  # out of scope/out of range
    matches_rejected: Mapped[int] = mapped_column(server_default="0")  # failed validation
    deliveries_loaded: Mapped[int] = mapped_column(BigInteger, server_default="0")
    import_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_runs.id", ondelete="SET NULL")
    )
    reconciliation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    similarity: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class SourceMatchChange(Base):
    __tablename__ = "source_match_changes"
    __table_args__ = (
        CheckConstraint(f"status IN {CHANGE_STATUSES}", name="status_valid"),
        UniqueConstraint("source_match_id", "new_sha256", name="uq_source_match_changes_version"),
        Index("ix_source_match_changes_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source_match_id: Mapped[str] = mapped_column(String(32))
    match_id: Mapped[int | None] = mapped_column(ForeignKey("matches.id", ondelete="SET NULL"))
    format: Mapped[str] = mapped_column(String(8))
    source_file: Mapped[str] = mapped_column(String(64))
    old_sha256: Mapped[str] = mapped_column(String(64))
    new_sha256: Mapped[str] = mapped_column(String(64))
    material: Mapped[bool] = mapped_column(Boolean)
    differences: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), server_default="pending")
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    detected_by_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("data_update_runs.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(String(80))
    decision_note: Mapped[str | None] = mapped_column(Text)
    applied_import_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_runs.id", ondelete="SET NULL")
    )
