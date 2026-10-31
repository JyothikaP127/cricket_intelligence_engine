"""Update scheduling and change descriptions (no database, no network)."""

import re
from datetime import UTC, datetime

from app.core.config import REPO_ROOT
from app.ingest.update import SCHEDULE_CRON, describe_differences, next_scheduled_check

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "cricsheet-update.yml"


def test_next_check_is_the_daily_slot() -> None:
    assert SCHEDULE_CRON == "17 2 * * *"
    early = datetime(2026, 10, 31, 1, 0, tzinfo=UTC)
    late = datetime(2026, 10, 31, 3, 0, tzinfo=UTC)
    assert next_scheduled_check(early) == datetime(2026, 10, 31, 2, 17, tzinfo=UTC)
    assert next_scheduled_check(late) == datetime(2026, 11, 1, 2, 17, tzinfo=UTC)


def test_the_workflow_runs_daily_only_when_enabled_and_never_overlaps() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.search(rf"- cron: \"{re.escape(SCHEDULE_CRON)}\"", text)
    assert "workflow_dispatch:" in text
    overlap = r"concurrency:\n\s+group: cricsheet-update\n\s+cancel-in-progress: false"
    assert re.search(overlap, text)
    # The variable switches only the schedule; a manual (supervised) run never needs it.
    manual = "github.event_name == 'workflow_dispatch'"
    assert f"if: {manual} || vars.CRICSHEET_UPDATES_ENABLED == 'true'" in text
    minutes = int(re.search(r"timeout-minutes: (\d+)", text).group(1))
    assert minutes <= 120
    assert "--timeout-minutes" in text and "--trigger" in text
    # Credentials only ever come from repository secrets.
    assert "postgresql://" not in text and "password:" not in text.lower()
    assert "${{ secrets.CRICSHEET_DATABASE_URL }}" in text
    # A temporary firewall rule, if used, is always removed, and leftovers of dead runs too.
    assert "if: always() && vars.CRICSHEET_DB_FIREWALL == 'azure'" in text
    assert "starts_with(name, 'gha-')" in text
    # The database URL is never given to the whole job (third-party actions).
    job_env = re.search(r"\n    env:\n((?:      .*\n)+)", text).group(1)
    assert "DATABASE_URL" not in job_env


def test_differences_name_what_changed() -> None:
    old = {
        "match": {"winner": "India", "venue_name": "Eden Gardens"},
        "innings": [{"innings_number": 1, "runs": 250, "deliveries": 300}],
        "players": ["India:aaaaaaaa", "India:bbbbbbbb"],
    }
    new = {
        "match": {"winner": "England", "venue_name": "Eden Gardens"},
        "innings": [{"innings_number": 1, "runs": 254, "deliveries": 300}],
        "players": ["India:aaaaaaaa", "India:cccccccc"],
    }
    assert describe_differences(old, new) == {
        "match.winner": {"old": "India", "new": "England"},
        "innings1.runs": {"old": 250, "new": 254},
        "players": {"removed": ["India:bbbbbbbb"], "added": ["India:cccccccc"]},
    }
    assert describe_differences(old, old) == {}
