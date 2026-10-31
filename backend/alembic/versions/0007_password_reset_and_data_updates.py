"""password reset tokens, account rate-limit kinds, Cricsheet update history

Adds three tables and widens one CHECK constraint. No existing row is changed.

- ``password_reset_tokens``: hashed single-use reset tokens (deleted with their user).
- ``auth_attempts.kind`` also allows reset_email, reset_ip, reset_confirm_ip and reauth_user.
- ``data_update_runs`` and ``source_match_changes``: automatic update history and the audit
  trail of Cricsheet files that changed after import.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-31 00:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "('login_email', 'login_ip', 'register_ip')"
NEW_KINDS = (
    "('login_email', 'login_ip', 'register_ip', 'reset_email', 'reset_ip', "
    "'reset_confirm_ip', 'reauth_user')"
)


def _now() -> sa.TextClause:
    return sa.text("now()")


def upgrade() -> None:
    op.drop_constraint(op.f("ck_auth_attempts_kind_valid"), "auth_attempts", type_="check")
    op.create_check_constraint(
        op.f("ck_auth_attempts_kind_valid"), "auth_attempts", f"kind IN {NEW_KINDS}"
    )

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_password_reset_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_password_reset_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_password_reset_tokens_token_hash")),
    )
    op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"])

    op.create_table(
        "data_update_runs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'running'"), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("formats", postgresql.ARRAY(sa.String(length=8)), nullable=False),
        sa.Column("sources", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("matches_new", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("matches_changed", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("matches_skipped", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("matches_rejected", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "deliveries_loaded", sa.BigInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("import_run_id", sa.BigInteger(), nullable=True),
        sa.Column("reconciliation", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("similarity", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint(
            "trigger IN ('schedule', 'manual')", name=op.f("ck_data_update_runs_trigger_valid")
        ),
        sa.CheckConstraint(
            "status IN ('running', 'no_changes', 'succeeded', 'completed_with_warnings', "
            "'failed', 'abandoned')",
            name=op.f("ck_data_update_runs_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["import_run_id"],
            ["import_runs.id"],
            name=op.f("fk_data_update_runs_import_run_id_import_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_update_runs")),
    )
    op.create_index("ix_data_update_runs_started_at", "data_update_runs", ["started_at"])

    op.create_table(
        "source_match_changes",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_match_id", sa.String(length=32), nullable=False),
        sa.Column("match_id", sa.BigInteger(), nullable=True),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("source_file", sa.String(length=64), nullable=False),
        sa.Column("old_sha256", sa.String(length=64), nullable=False),
        sa.Column("new_sha256", sa.String(length=64), nullable=False),
        sa.Column("material", sa.Boolean(), nullable=False),
        sa.Column("differences", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("detected_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column(
            "last_seen_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False
        ),
        sa.Column("detected_by_run_id", sa.BigInteger(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.String(length=80), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("applied_import_run_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'applied', 'dismissed', 'superseded')",
            name=op.f("ck_source_match_changes_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            name=op.f("fk_source_match_changes_match_id_matches"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["detected_by_run_id"],
            ["data_update_runs.id"],
            name=op.f("fk_source_match_changes_detected_by_run_id_data_update_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["applied_import_run_id"],
            ["import_runs.id"],
            name=op.f("fk_source_match_changes_applied_import_run_id_import_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_match_changes")),
        sa.UniqueConstraint(
            "source_match_id", "new_sha256", name="uq_source_match_changes_version"
        ),
    )
    op.create_index("ix_source_match_changes_status", "source_match_changes", ["status"])


def downgrade() -> None:
    op.drop_index("ix_source_match_changes_status", table_name="source_match_changes")
    op.drop_table("source_match_changes")
    op.drop_index("ix_data_update_runs_started_at", table_name="data_update_runs")
    op.drop_table("data_update_runs")
    op.drop_index("ix_password_reset_tokens_user_id", table_name="password_reset_tokens")
    op.drop_table("password_reset_tokens")
    # Rows of the new kinds would violate the old constraint; they are short-lived counters.
    op.execute(
        "DELETE FROM auth_attempts WHERE kind NOT IN ('login_email', 'login_ip', 'register_ip')"
    )
    op.drop_constraint(op.f("ck_auth_attempts_kind_valid"), "auth_attempts", type_="check")
    op.create_check_constraint(
        op.f("ck_auth_attempts_kind_valid"), "auth_attempts", f"kind IN {OLD_KINDS}"
    )
