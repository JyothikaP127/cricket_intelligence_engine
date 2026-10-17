"""Compare the cricket data in two databases (read-only), e.g. local and production.

Usage (from ``backend/``)::

    $env:SOURCE_DATABASE_URL = "..."; $env:TARGET_DATABASE_URL = "..."   # PowerShell
    python scripts/compare_databases.py

Both URLs are read from environment variables so they never appear in shell history or output.
Checks row counts for every cricket table, the migration revision, and a fingerprint of every
match's source ID and content hash (so a match changed or missing on either side is detected).
Account tables (users, sessions, favourites, ...) are never read. Exit code 1 on any difference.
"""

import hashlib
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, func, pool, select, table, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import normalise_database_url

CRICKET_TABLES = (
    "people",
    "person_aliases",
    "person_identifiers",
    "teams",
    "venues",
    "matches",
    "match_players",
    "match_officials",
    "match_awards",
    "innings",
    "innings_powerplays",
    "innings_absent_hurt",
    "deliveries",
    "wickets",
    "wicket_fielders",
    "delivery_reviews",
    "delivery_replacements",
    "player_format_features",
    "similarity_builds",
)


def snapshot(url: str) -> dict:
    engine = create_engine(normalise_database_url(url), poolclass=pool.NullPool)
    with engine.connect() as conn:
        counts = {
            t: conn.execute(select(func.count()).select_from(table(t))).scalar_one()
            for t in CRICKET_TABLES
        }
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        digest = hashlib.sha256()
        for source_id, sha in conn.execute(
            text("SELECT source_match_id, content_sha256 FROM matches ORDER BY source_match_id")
        ):
            digest.update(f"{source_id}:{sha}\n".encode())
        size = conn.execute(text("SELECT pg_database_size(current_database())")).scalar_one()
    engine.dispose()
    return {
        "counts": counts,
        "revision": revision,
        "matches_digest": digest.hexdigest(),
        "bytes": size,
    }


def main() -> int:
    source_url, target_url = (
        os.environ.get("SOURCE_DATABASE_URL"),
        os.environ.get("TARGET_DATABASE_URL"),
    )
    if not source_url or not target_url:
        print("error: set SOURCE_DATABASE_URL and TARGET_DATABASE_URL", file=sys.stderr)
        return 2
    source, target = snapshot(source_url), snapshot(target_url)
    ok = True
    print(f"{'table':<24} {'source':>10} {'target':>10}")
    for name in CRICKET_TABLES:
        a, b = source["counts"][name], target["counts"][name]
        ok &= a == b
        print(f"{name:<24} {a:>10} {b:>10}  {'OK' if a == b else 'DIFFERENT'}")
    for key in ("revision", "matches_digest"):
        same = source[key] == target[key]
        ok &= same
        print(
            f"{key:<24} {'same' if same else 'DIFFERENT'} ({source[key][:16]} / {target[key][:16]})"
        )
    mb_source, mb_target = source["bytes"] / 2**20, target["bytes"] / 2**20
    print(f"database size: source {mb_source:.0f} MB, target {mb_target:.0f} MB")
    print("IDENTICAL cricket data" if ok else "DIFFERENCES FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
