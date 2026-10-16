from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

IMPORT_STATUSES = ("running", "succeeded", "completed_with_errors", "failed")


class ImportRun(Base):
    """One run of the ingestion pipeline (``validate`` or ``import``)."""

    __tablename__ = "import_runs"
    __table_args__ = (CheckConstraint(f"status IN {IMPORT_STATUSES}", name="status_valid"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source: Mapped[str] = mapped_column(String(64))
    dataset: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), server_default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    files_processed: Mapped[int] = mapped_column(server_default="0")
    files_skipped: Mapped[int] = mapped_column(server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)

    # Added in migration 0002.
    command: Mapped[str] = mapped_column(String(16), server_default="import")
    formats: Mapped[list[str] | None] = mapped_column(ARRAY(String(8)))
    date_from: Mapped[date | None] = mapped_column(Date)  # NULL = no lower bound
    date_to: Mapped[date | None] = mapped_column(Date)  # NULL = no upper bound
    matches_discovered: Mapped[int] = mapped_column(server_default="0")
    matches_selected: Mapped[int] = mapped_column(server_default="0")
    matches_inserted: Mapped[int] = mapped_column(server_default="0")
    matches_updated: Mapped[int] = mapped_column(server_default="0")
    matches_unchanged: Mapped[int] = mapped_column(server_default="0")
    matches_rejected: Mapped[int] = mapped_column(server_default="0")
    deliveries_loaded: Mapped[int] = mapped_column(BigInteger, server_default="0")
    report_path: Mapped[str | None] = mapped_column(Text)
    # Full machine-readable counters (also written to the data-quality report).
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class ImportIssue(Base):
    """A validation finding for one file or match in an import run."""

    __tablename__ = "import_issues"
    __table_args__ = (
        CheckConstraint("severity IN ('error', 'warning')", name="severity_valid"),
        Index("ix_import_issues_run_code", "import_run_id", "code"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    import_run_id: Mapped[int] = mapped_column(ForeignKey("import_runs.id", ondelete="CASCADE"))
    severity: Mapped[str] = mapped_column(String(8))
    code: Mapped[str] = mapped_column(String(64))
    source_file: Mapped[str | None] = mapped_column(Text)
    source_match_id: Mapped[str | None] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(Text)
    context: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
