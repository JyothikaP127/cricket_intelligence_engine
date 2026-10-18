"""allow the IPL format in matches, saved comparisons and similarity features

Only widens three CHECK constraints; no data is changed and no table is added.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-18 00:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, constraint, old values, new values)
CHECKS = (
    (
        "matches",
        "ck_matches_format_valid",
        "('TEST', 'ODI', 'T20I')",
        "('TEST', 'ODI', 'T20I', 'IPL')",
    ),
    (
        "player_format_features",
        "ck_player_format_features_format_valid",
        "('TEST', 'ODI', 'T20I')",
        "('TEST', 'ODI', 'T20I', 'IPL')",
    ),
    (
        "saved_comparisons",
        "ck_saved_comparisons_format_valid",
        "('test', 'odi', 't20i')",
        "('test', 'odi', 't20i', 'ipl')",
    ),
)


def _replace(table: str, name: str, values: str) -> None:
    op.drop_constraint(op.f(name), table, type_="check")
    op.create_check_constraint(op.f(name), table, f"format IN {values}")


def upgrade() -> None:
    for table, name, _old, new in CHECKS:
        _replace(table, name, new)


def downgrade() -> None:
    # Non-destructive: existing IPL rows are kept (the old constraint is added NOT VALID, so
    # it applies to new rows only). Delete IPL data separately if it must go.
    for table, name, old, _new in CHECKS:
        op.drop_constraint(op.f(name), table, type_="check")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK (format IN {old}) NOT VALID")
