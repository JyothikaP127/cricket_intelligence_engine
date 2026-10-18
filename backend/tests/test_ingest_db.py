"""Import pipeline against the PostgreSQL test database (TEST_DATABASE_URL, name ends in _test).

The schema is migrated down and up once per module; data tables are truncated before each test.
"""

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, insert, pool, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR
from app.ingest import load as load_module
from app.ingest.pipeline import Selection, run_import
from app.ingest.report import build_report, database_checks, write_report
from app.ingest.sources import MatchFormat
from app.models import ImportIssue, ImportRun, Match
from tests.ingest_support import FIXTURE_IDS, FIXTURE_PEOPLE, build_raw_dir, derived, fixture_bytes

pytestmark = pytest.mark.db

ALL = Selection(formats=list(MatchFormat), date_from=None, date_to=None)
DATA_TABLES = "people, teams, venues, matches, import_runs"


@pytest.fixture(scope="module")
def migrated(test_database_url: str) -> Iterator[Engine]:
    # A lock wait (e.g. a connection left open by a test) fails fast instead of hanging.
    engine = create_engine(
        test_database_url,
        poolclass=pool.NullPool,
        connect_args={"options": "-c lock_timeout=15000"},
    )
    with engine.begin() as connection:
        config = Config(str(BACKEND_DIR / "alembic.ini"))
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def engine(migrated: Engine) -> Engine:
    with migrated.begin() as conn:
        conn.execute(text(f"TRUNCATE {DATA_TABLES} RESTART IDENTITY CASCADE"))
    return migrated


def count(engine: Engine, sql: str) -> int:
    with Session(engine) as conn:
        return conn.execute(text(sql)).scalar_one()


def expected_deliveries() -> int:
    import json

    total = 0
    for ids in FIXTURE_IDS.values():
        for mid in ids:
            data = json.loads(fixture_bytes(mid))
            total += sum(len(o["deliveries"]) for i in data["innings"] for o in i["overs"])
    return total


def test_import_loads_every_fixture_faithfully(engine: Engine, tmp_path) -> None:
    run_id, stats = run_import(engine, build_raw_dir(tmp_path), ALL)
    assert dict(stats.loaded) == {"inserted": 18}
    assert count(engine, "SELECT count(*) FROM matches") == 18
    assert count(engine, "SELECT count(*) FROM deliveries") == expected_deliveries()
    assert count(engine, "SELECT count(*) FROM people") == FIXTURE_PEOPLE
    assert count(engine, "SELECT count(*) FROM person_identifiers") > 0
    assert count(engine, "SELECT count(*) FROM matches WHERE format = 'T20I'") == 11
    assert count(engine, "SELECT count(*) FROM innings WHERE is_super_over") == 4
    # IPL: a separate format; Cricsheet's season labels are stored unchanged.
    assert count(engine, "SELECT count(*) FROM matches WHERE format = 'IPL'") == 3
    assert (
        count(
            engine,
            """SELECT count(*) FROM matches WHERE format = 'IPL' AND team_type = 'club'
               AND event_name = 'Indian Premier League'
               AND season IN ('2007/08', '2020/21', '2023')""",
        )
        == 3
    )
    # Impact Player (2023): the replacement is stored and both players are in the squad of 12.
    assert (
        count(
            engine,
            """SELECT count(*) FROM delivery_replacements r
               JOIN deliveries d ON d.id = r.delivery_id JOIN innings i ON i.id = d.innings_id
               JOIN matches m ON m.id = i.match_id
               WHERE m.source_match_id = '1359475' AND r.reason = 'impact_player'""",
        )
        == 2
    )
    assert (
        count(
            engine,
            """SELECT count(*) FROM match_players mp JOIN matches m ON m.id = mp.match_id
               WHERE m.source_match_id = '1359475'""",
        )
        == 24
    )
    # Optional/absent source values are NULL, not zero.
    assert (
        count(engine, "SELECT count(*) FROM matches WHERE format = 'TEST' AND overs_limit IS NULL")
        == 2
    )
    assert (
        count(
            engine,
            """SELECT count(*) FROM match_officials o JOIN matches m ON m.id = o.match_id
                            WHERE m.source_match_id = '1511998'""",
        )
        == 0
    )
    assert (
        count(
            engine,
            """SELECT count(*) FROM matches WHERE source_match_id = '1407719'
                            AND outcome_method = 'Awarded' AND outcome_by_runs IS NULL
                            AND outcome_by_wickets IS NULL""",
        )
        == 1
    )
    assert count(engine, "SELECT count(*) FROM wickets WHERE kind = 'retired not out'") >= 1
    assert (
        count(
            engine,
            """SELECT count(*) FROM wicket_fielders
                            WHERE person_id IS NULL AND is_substitute""",
        )
        >= 1
    )
    assert count(engine, "SELECT count(*) FROM deliveries WHERE penalty > 0") >= 1
    assert count(engine, "SELECT count(*) FROM delivery_reviews") >= 1
    assert count(engine, "SELECT count(*) FROM delivery_replacements") >= 1
    assert count(engine, "SELECT count(*) FROM innings_absent_hurt") >= 1
    assert count(engine, "SELECT count(*) FROM deliveries WHERE runs_non_boundary") >= 1
    assert count(engine, "SELECT count(*) FROM venues WHERE cricsheet_id IS NOT NULL") >= 1
    # Source order preserved: sequence follows over/ball order within each innings.
    assert (
        count(
            engine,
            """SELECT count(*) FROM (
        SELECT sequence, row_number() OVER (PARTITION BY innings_id
                                            ORDER BY over_number, ball_in_over) AS rn
        FROM deliveries) x WHERE sequence <> rn""",
        )
        == 0
    )

    with Session(engine) as conn:
        run = conn.execute(select(ImportRun).where(ImportRun.id == run_id)).scalar_one()
    assert run.status == "succeeded" and run.finished_at is not None
    assert (run.matches_selected, run.matches_inserted, run.matches_rejected) == (18, 18, 0)
    assert run.deliveries_loaded == expected_deliveries()
    assert run.formats == ["TEST", "ODI", "T20I", "IPL"] and run.date_from is None
    assert run.summary["matches"]["selected"] == {"TEST": 2, "ODI": 2, "T20I": 11, "IPL": 3}


def test_reimport_is_idempotent(engine: Engine, tmp_path) -> None:
    raw = build_raw_dir(tmp_path)
    run_import(engine, raw, ALL)
    before = count(engine, "SELECT count(*) FROM deliveries")
    _, stats = run_import(engine, raw, ALL)
    assert dict(stats.loaded) == {"unchanged": 18}
    assert count(engine, "SELECT count(*) FROM matches") == 18
    assert count(engine, "SELECT count(*) FROM deliveries") == before
    assert count(engine, "SELECT count(*) FROM people") == FIXTURE_PEOPLE
    assert count(engine, "SELECT matches_unchanged FROM import_runs ORDER BY id DESC LIMIT 1") == 18


def test_changed_source_file_updates_match_in_place(engine: Engine, tmp_path) -> None:
    run_import(engine, build_raw_dir(tmp_path / "v1"), ALL)
    original_id = count(engine, "SELECT id FROM matches WHERE source_match_id = '1424761'")
    deliveries = count(engine, "SELECT count(*) FROM deliveries")

    def revise(d):
        d["meta"]["revision"] += 1
        d["info"]["event"]["name"] = "Revised event name"

    members = {f"{m}.json": fixture_bytes(m) for m in FIXTURE_IDS["t20s_male_json"]}
    members["1424761.json"] = derived("1424761", revise)
    _, stats = run_import(
        engine, build_raw_dir(tmp_path / "v2", members={"t20s_male_json": members}), ALL
    )
    assert dict(stats.loaded) == {"updated": 1, "unchanged": 17}
    assert count(engine, "SELECT id FROM matches WHERE source_match_id = '1424761'") == original_id
    assert (
        count(engine, "SELECT count(*) FROM matches WHERE event_name = 'Revised event name'") == 1
    )
    assert (
        count(engine, "SELECT count(*) FROM deliveries") == deliveries
    )  # replaced, not duplicated


def test_force_reload_rewrites_everything(engine: Engine, tmp_path) -> None:
    raw = build_raw_dir(tmp_path)
    run_import(engine, raw, ALL)
    _, stats = run_import(engine, raw, ALL, force=True)
    assert dict(stats.loaded) == {"updated": 18}
    assert count(engine, "SELECT count(*) FROM deliveries") == expected_deliveries()


def test_a_failing_match_is_rolled_back_alone(engine: Engine, tmp_path, monkeypatch) -> None:
    original = load_module.MatchLoader._load_deliveries

    def explode(self, conn, innings_id, deliveries, ids, team, m):
        if m.source_match_id == "1535418":
            original(self, conn, innings_id, deliveries, ids, team, m)  # write rows, then fail
            raise RuntimeError("simulated failure mid-match")
        return original(self, conn, innings_id, deliveries, ids, team, m)

    monkeypatch.setattr(load_module.MatchLoader, "_load_deliveries", explode)
    run_id, stats = run_import(engine, build_raw_dir(tmp_path), ALL)
    assert stats.loaded["inserted"] == 17 and stats.rejected["T20I"] == 1
    assert count(engine, "SELECT count(*) FROM matches WHERE source_match_id = '1535418'") == 0
    assert (
        count(
            engine,
            "SELECT count(*) FROM innings i LEFT JOIN matches m ON m.id = i.match_id "
            "WHERE m.id IS NULL",
        )
        == 0
    )
    with Session(engine) as conn:
        run = conn.execute(select(ImportRun).where(ImportRun.id == run_id)).scalar_one()
        issue = conn.execute(
            select(ImportIssue).where(
                ImportIssue.import_run_id == run_id, ImportIssue.code == "load_failed"
            )
        ).scalar_one()
    assert run.status == "completed_with_errors" and run.matches_rejected == 1
    assert issue.source_match_id == "1535418" and "simulated failure" in issue.message

    monkeypatch.setattr(load_module.MatchLoader, "_load_deliveries", original)
    _, recovery = run_import(engine, build_raw_dir(tmp_path / "again"), ALL)  # rerun recovers
    assert dict(recovery.loaded) == {"inserted": 1, "unchanged": 17}


def test_failed_update_keeps_the_previous_version(engine: Engine, tmp_path, monkeypatch) -> None:
    run_import(engine, build_raw_dir(tmp_path / "v1"), ALL)
    sha_before = count(
        engine, "SELECT content_sha256 FROM matches WHERE source_match_id = '1424761'"
    )
    deliveries_before = count(engine, "SELECT count(*) FROM deliveries")

    members = {f"{m}.json": fixture_bytes(m) for m in FIXTURE_IDS["t20s_male_json"]}
    members["1424761.json"] = derived("1424761", lambda d: d["meta"].update(revision=99))

    def fail(self, conn, match_id, m):
        raise RuntimeError("simulated failure during update")

    monkeypatch.setattr(load_module.MatchLoader, "_load_children", fail)
    run_import(engine, build_raw_dir(tmp_path / "v2", members={"t20s_male_json": members}), ALL)
    assert count(
        engine, "SELECT content_sha256 FROM matches WHERE source_match_id = '1424761'"
    ) == (sha_before)
    assert count(engine, "SELECT count(*) FROM deliveries") == deliveries_before


def test_invalid_records_are_rejected_and_reported(engine: Engine, tmp_path) -> None:
    members = {f"{m}.json": fixture_bytes(m) for m in FIXTURE_IDS["t20s_male_json"]}
    members["9000011.json"] = derived(
        "1424761",
        lambda d: d["innings"][0]["overs"][0]["deliveries"][0].update(batter="Not Registered"),
    )
    members["9000012.json"] = b"{broken"
    run_id, stats = run_import(
        engine, build_raw_dir(tmp_path, members={"t20s_male_json": members}), ALL
    )
    assert stats.rejected["T20I"] == 2 and stats.loaded["inserted"] == 18
    assert count(engine, "SELECT count(*) FROM matches WHERE source_match_id LIKE '900001%'") == 0
    with Session(engine) as conn:
        codes = set(
            conn.execute(
                select(ImportIssue.code).where(ImportIssue.import_run_id == run_id)
            ).scalars()
        )
    assert {"unmapped_player", "invalid_json"} <= codes


def test_run_is_marked_failed_on_fatal_error(engine: Engine, tmp_path) -> None:
    with pytest.raises(RuntimeError, match="register files are missing"):
        run_import(engine, build_raw_dir(tmp_path, include_register=False), ALL)
    with Session(engine) as conn:
        run = conn.execute(select(ImportRun).order_by(ImportRun.id.desc())).scalars().first()
    assert run.status == "failed" and "register files are missing" in run.error_message
    assert run.finished_at is not None


def test_date_range_is_respected_in_the_database(engine: Engine, tmp_path) -> None:
    from datetime import date

    _, stats = run_import(
        engine, build_raw_dir(tmp_path), Selection([MatchFormat.T20I], date(2023, 1, 1), None)
    )
    assert stats.loaded["inserted"] == 6
    assert count(engine, "SELECT count(*) FROM matches WHERE start_date < '2023-01-01'") == 0
    assert count(engine, "SELECT count(*) FROM matches WHERE format <> 'T20I'") == 0


def test_database_constraints(engine: Engine, tmp_path) -> None:
    run_import(engine, build_raw_dir(tmp_path), ALL)
    statements = [
        "INSERT INTO matches (source_match_id, format, match_type, gender, team_type, start_date, "
        "end_date, dates, season, team1_id, team2_id, balls_per_over, data_version, "
        "source_archive, content_sha256) SELECT source_match_id, format, match_type, gender, "
        "team_type, start_date, end_date, dates, season, team1_id, team2_id, balls_per_over, "
        "data_version, source_archive, content_sha256 FROM matches LIMIT 1",  # duplicate ID
        "UPDATE matches SET format = 'T20' WHERE id = 1",
        "UPDATE matches SET team2_id = team1_id WHERE id = 1",
        "UPDATE deliveries SET runs_batter = -1 WHERE id = 1",
        "UPDATE deliveries SET sequence = sequence + 1 WHERE id = 1",  # collides with next ball
        "UPDATE wicket_fielders SET person_id = NULL, is_substitute = false "
        "WHERE person_id IS NOT NULL",
        "INSERT INTO people (id, name) VALUES ('NOT-HEX!', 'x')",
        "UPDATE import_runs SET status = 'done'",
        "INSERT INTO deliveries (innings_id, sequence, over_number, ball_in_over, batter_id, "
        "bowler_id, non_striker_id, runs_batter, runs_extras, runs_total) VALUES "
        "(1, 9999, 0, 99, 'ffffffff', 'ffffffff', 'ffffffff', 0, 0, 0)",  # unknown person (FK)
    ]
    for sql in statements:
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(text(sql))


def test_report_from_database_has_no_integrity_violations(engine: Engine, tmp_path) -> None:
    run_id, stats = run_import(engine, build_raw_dir(tmp_path / "raw"), ALL)
    checks = database_checks(engine)
    for key in (
        "duplicate_source_match_ids",
        "duplicate_delivery_sequence_keys",
        "duplicate_delivery_over_ball_keys",
        "innings_sequence_gaps",
        "innings_number_gaps",
        "runs_total_mismatch",
        "extras_breakdown_mismatch",
    ):
        assert checks[key] == 0, key
    assert checks["matches_total"] == 18
    assert checks["deliveries_total"] == expected_deliveries()
    assert {r["format"] for r in checks["matches_by_format"]} == {"TEST", "ODI", "T20I", "IPL"}
    by_format = checks["deliveries_by_format"]
    assert {"format", "deliveries", "batters", "bowlers"} == set(by_format[0])
    assert sum(r["deliveries"] for r in by_format) == expected_deliveries()
    assert sum(r["matches"] for r in checks["matches_by_format"]) == 18
    report = build_report(
        stats.as_dict(),
        run={"id": run_id, "status": "succeeded", "started_at": "x", "finished_at": "y"},
        database=checks,
    )
    _, md = write_report(report, tmp_path / "processed", f"import_run_{run_id}")
    text_md = md.read_text(encoding="utf-8")
    assert "## Database contents" in text_md and "duplicate_delivery_sequence_keys" in text_md


def test_import_issue_rows_reference_their_run(engine: Engine) -> None:
    with engine.begin() as conn:
        run_id = conn.execute(
            insert(ImportRun).values(source="cricsheet", dataset="x").returning(ImportRun.id)
        ).scalar_one()
        conn.execute(
            insert(ImportIssue).values(
                import_run_id=run_id, severity="warning", code="c", message="m"
            )
        )
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.execute(
                insert(ImportIssue).values(
                    import_run_id=run_id, severity="fatal", code="c", message="m"
                )
            )
        assert conn.execute(select(Match)).first() is None


def _snapshot(engine: Engine) -> dict[str, tuple]:
    """source_match_id -> (row id, content hash, updated_at, delivery count)."""
    with Session(engine) as conn:
        rows = conn.execute(
            text(
                "SELECT m.source_match_id, m.id, m.content_sha256, m.updated_at, count(d.id) "
                "FROM matches m LEFT JOIN innings i ON i.match_id = m.id "
                "LEFT JOIN deliveries d ON d.innings_id = i.id GROUP BY m.id"
            )
        ).all()
    return {r[0]: tuple(r[1:]) for r in rows}


@pytest.mark.parametrize("fmt", list(MatchFormat))
def test_historical_backfill_adds_older_matches_and_preserves_recent_ones(
    engine: Engine, tmp_path, fmt: MatchFormat
) -> None:
    from datetime import date

    raw = build_raw_dir(tmp_path, include_extra=True)
    run_import(engine, raw, Selection([fmt], date(2023, 1, 1), None))
    recent = _snapshot(engine)
    assert (
        recent
        and count(engine, "SELECT count(*) FROM matches WHERE start_date < '2023-01-01'") == 0
    )

    _, stats = run_import(engine, raw, Selection([fmt], date(2000, 1, 1), None))
    after = _snapshot(engine)
    older = set(after) - set(recent)
    assert older, f"the fixtures contain pre-2023 {fmt} matches"
    assert stats.loaded["inserted"] == len(older)
    assert stats.loaded["unchanged"] == len(recent)
    assert {k: after[k] for k in recent} == recent  # same IDs, hashes, timestamps, deliveries
    assert count(engine, "SELECT count(*) - count(DISTINCT source_match_id) FROM matches") == 0
    assert count(engine, "SELECT min(start_date) < '2023-01-01' FROM matches") == 1

    _, again = run_import(engine, raw, Selection([fmt], date(2000, 1, 1), None))
    assert dict(again.loaded) == {"unchanged": len(after)}
    assert _snapshot(engine) == after


def test_interrupted_backfill_resumes_without_duplicates(
    engine: Engine, tmp_path, monkeypatch
) -> None:
    from datetime import date

    raw = build_raw_dir(tmp_path, include_extra=True)
    run_import(engine, raw, Selection(list(MatchFormat), date(2023, 1, 1), None))
    recent = _snapshot(engine)
    original = load_module.MatchLoader._load
    calls = {"n": 0}

    def crash_after_two_inserts(self, match, *, force):
        if match.start_date < date(2023, 1, 1):
            calls["n"] += 1
            if calls["n"] > 2:
                raise KeyboardInterrupt  # e.g. the user stops the backfill part-way
        return original(self, match, force=force)

    monkeypatch.setattr(load_module.MatchLoader, "_load", crash_after_two_inserts)
    with pytest.raises(KeyboardInterrupt):
        run_import(engine, raw, Selection(list(MatchFormat), date(2000, 1, 1), None))
    partial = _snapshot(engine)
    assert len(partial) == len(recent) + 2
    assert {k: partial[k] for k in recent} == recent
    with Session(engine) as conn:
        run = conn.execute(select(ImportRun).order_by(ImportRun.id.desc())).scalars().first()
    assert run.status == "failed" and run.finished_at is not None

    monkeypatch.setattr(load_module.MatchLoader, "_load", original)
    _, resumed = run_import(engine, raw, Selection(list(MatchFormat), date(2000, 1, 1), None))
    assert resumed.loaded["unchanged"] == len(recent) + 2
    final = _snapshot(engine)
    assert {k: final[k] for k in partial} == partial
    assert count(engine, "SELECT count(*) - count(DISTINCT source_match_id) FROM matches") == 0


def test_long_review_decisions_from_historical_files_load(engine: Engine, tmp_path) -> None:
    """Older files record review decisions such as "technical failure" (17 characters)."""

    def technical_failure(data: dict) -> None:
        for innings in data["innings"]:
            for over in innings["overs"]:
                for delivery in over["deliveries"]:
                    if "review" in delivery:
                        delivery["review"]["decision"] = "technical failure"
                        return
        raise AssertionError("fixture has no review")

    members = {f"{m}.json": fixture_bytes(m) for m in FIXTURE_IDS["t20s_male_json"]}
    members["1187669.json"] = derived("1187669", technical_failure)
    _, stats = run_import(engine, build_raw_dir(tmp_path, members={"t20s_male_json": members}), ALL)
    assert not stats.rejected
    assert (
        count(engine, "SELECT count(*) FROM delivery_reviews WHERE decision = 'technical failure'")
        == 1
    )
