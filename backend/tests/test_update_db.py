"""Automatic Cricsheet updates against the PostgreSQL test database.

All HTTP goes to a fake Cricsheet server that serves archives assembled from the real fixture
match files and honours If-Modified-Since; no network access is used.
"""

import io
import json
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, pool, select, text

from app.core.config import BACKEND_DIR
from app.ingest import update as update_module
from app.ingest.download import Downloader
from app.ingest.http import HttpResponse
from app.ingest.pipeline import Selection, run_import
from app.ingest.sources import MatchFormat
from app.ingest.update import (
    LOCK_KEY,
    ChangeError,
    UpdateBusy,
    UpdateOptions,
    apply_change,
    dismiss_change,
    list_changes,
    match_fingerprint,
    run_update,
    update_status,
)
from app.main import create_app
from app.models import Match
from tests.conftest import make_settings
from tests.ingest_support import (
    ARCHIVE_NAMES,
    FIXTURE_IDS,
    FIXTURES,
    build_raw_dir,
    fixture_bytes,
    load_fixture,
)

pytestmark = pytest.mark.db

BASE = "https://cricsheet.example"
NEW_TEST = "352662"  # held back from the baseline, published later
NEW_IPL = "1216547"  # ABD v Bumrah (27 off 8), held back from the baseline
CHANGED = "1387604"  # a Test that is imported, then revised at the source
REGISTRY = load_fixture(NEW_IPL)["info"]["registry"]["people"]
ABD, BUMRAH = REGISTRY["AB de Villiers"], REGISTRY["JJ Bumrah"]
CRICKET_TABLES = (
    "matches, people, teams, venues, import_runs, data_update_runs, source_match_changes, "
    "player_format_features, similarity_builds"
)
DATES = (
    "Wed, 14 Oct 2026 22:22:45 GMT",
    "Sat, 31 Oct 2026 03:00:00 GMT",
    "Sun, 01 Nov 2026 03:00:00 GMT",
    "Mon, 02 Nov 2026 03:00:00 GMT",
)


# --- fake Cricsheet ------------------------------------------------------------------------------


def archive_bytes(
    name: str, members: dict[str, bytes], *, licence: bool = True, stamp=(2026, 10, 31, 3, 0, 0)
) -> bytes:
    """A Cricsheet-shaped zip. Member timestamps are fixed, so equal content gives equal bytes
    (pass another ``stamp`` to imitate Cricsheet rebuilding an unchanged archive)."""
    files = {**members, "README.txt": (FIXTURES / "readme" / f"{name}.txt").read_bytes()}
    if licence:
        files["LICENSE.txt"] = (FIXTURES / "LICENSE.txt").read_bytes()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for member, data in files.items():
            archive.writestr(zipfile.ZipInfo(member, date_time=stamp), data)
    return buffer.getvalue()


def members_of(name: str, *, without: tuple[str, ...] = (), replace=None) -> dict[str, bytes]:
    members = {f"{mid}.json": fixture_bytes(mid) for mid in FIXTURE_IDS[name] if mid not in without}
    for mid, data in (replace or {}).items():
        members[f"{mid}.json"] = data
    return members


class FakeCricsheet:
    """Serves {path: (body, last_modified)}; queued failures are returned first."""

    def __init__(self) -> None:
        self.files: dict[str, tuple[bytes, str]] = {}
        self.failures: dict[str, list] = {}
        self.requests: list[tuple[str, dict]] = []

    def publish(self, path: str, body: bytes, last_modified: str) -> None:
        self.files[path] = (body, last_modified)

    def publish_archives(self, last_modified: str, stamp=None, **overrides: dict) -> None:
        for name in ARCHIVE_NAMES:
            members = overrides.get(name) or members_of(name)
            body = archive_bytes(name, members, **({"stamp": stamp} if stamp else {}))
            self.publish(f"downloads/{name}.zip", body, last_modified)
        for csv_name in ("people.csv", "names.csv"):
            body = (FIXTURES / "register" / csv_name).read_bytes()
            self.publish(f"register/{csv_name}", body, DATES[0])

    @property
    def downloads(self) -> list[str]:
        return [url for url, headers in self.requests if "If-Modified-Since" not in headers]

    @contextmanager
    def stream(self, url, headers, timeout):
        self.requests.append((url, dict(headers)))
        path = url.removeprefix(f"{BASE}/")
        queued = self.failures.get(path)
        if queued:
            failure = queued.pop(0)
            if isinstance(failure, Exception):
                raise failure
            yield HttpResponse(failure, {})
            return
        body, last_modified = self.files[path]
        if headers.get("If-Modified-Since") == last_modified:
            yield HttpResponse(304, {"last-modified": last_modified})
            return
        content_type = "application/zip" if path.endswith(".zip") else "text/csv"
        yield HttpResponse(
            200,
            {
                "content-type": content_type,
                "content-length": str(len(body)),
                "last-modified": last_modified,
            },
            iter([body]),
        )


# --- fixtures ------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def engine(test_database_url: str) -> Iterator[Engine]:
    eng = create_engine(
        test_database_url,
        poolclass=pool.NullPool,
        connect_args={"options": "-c lock_timeout=15000"},
    )
    with eng.begin() as connection:
        config = Config(str(BACKEND_DIR / "alembic.ini"))
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine: Engine, tmp_path: Path) -> Engine:
    """The baseline: every fixture match except NEW_TEST and NEW_IPL, imported normally."""
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {CRICKET_TABLES} RESTART IDENTITY CASCADE"))
    raw = build_raw_dir(
        tmp_path / "baseline",
        members={
            "tests_male_json": members_of("tests_male_json", without=(NEW_TEST,)),
            "ipl_male_json": members_of("ipl_male_json", without=(NEW_IPL,)),
        },
    )
    run_import(engine, raw, Selection(list(MatchFormat), None, None))
    return engine


@pytest.fixture
def server() -> FakeCricsheet:
    fake = FakeCricsheet()
    fake.publish_archives(DATES[1])  # the full fixture set: two matches are new
    return fake


@pytest.fixture
def settings(test_database_url: str, tmp_path: Path):
    return make_settings(database_url=test_database_url, data_raw_dir=tmp_path / "raw")


def downloader_for(settings, server: FakeCricsheet) -> Downloader:
    return Downloader(settings.data_raw_dir, BASE, server, sleep=lambda _seconds: None)


def update(db, settings, server, **options) -> update_module.UpdateResult:
    opts = UpdateOptions(formats=list(MatchFormat), **options)
    return run_update(db, settings, opts, downloader=downloader_for(settings, server))


def scalar(engine: Engine, sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def counts(engine: Engine) -> tuple[int, int, int]:
    with engine.connect() as conn:
        return tuple(
            conn.execute(
                text(
                    "SELECT (SELECT count(*) FROM matches), (SELECT count(*) FROM innings), "
                    "(SELECT count(*) FROM deliveries)"
                )
            ).one()
        )


def revised_tests(change) -> dict[str, bytes]:
    """The Test archive's members with ``CHANGED`` revised by ``change``."""
    return members_of("tests_male_json", replace={CHANGED: revised(CHANGED, change)})


def revised(match_id: str, change) -> bytes:
    data = load_fixture(match_id)
    change(data)
    return json.dumps(data).encode()


# --- new matches, idempotency --------------------------------------------------------------------


def test_new_matches_are_imported_once_and_repeat_runs_change_nothing(db, settings, server) -> None:
    before = counts(db)
    first = update(db, settings, server)
    assert first.status == "succeeded", first.error
    assert first.matches_new == 2 and first.matches_changed == 0 and first.matches_rejected == 0
    assert sorted(first.formats_gained) == ["IPL", "TEST"]
    assert first.reconciliation["internal_failures"] == 0
    assert first.reconciliation["matches"] == 2
    assert first.reconciliation["identity"]["shared_cricinfo_ids"] == []
    assert {s["format"] for s in first.similarity["built"]} == {"TEST", "IPL"}
    after = counts(db)
    assert after[0] == before[0] + 2 and after[2] > before[2]
    assert scalar(db, "SELECT count(*) FROM matches WHERE source_match_id = :m", m=NEW_IPL) == 1
    inserted = "SELECT matches_inserted FROM import_runs WHERE id = :i"
    assert scalar(db, inserted, i=first.import_run_id) == 2

    # Nothing changed at the source: conditional requests only, no downloads, nothing imported.
    server.requests.clear()
    second = update(db, settings, server)
    assert second.status == "no_changes" and second.matches_new == 0
    assert all(h.get("If-Modified-Since") == DATES[1] for _, h in server.requests)
    assert server.downloads == []
    assert counts(db) == after

    # The server re-dates the archives but the bytes are identical: nothing is re-read.
    server.publish_archives(DATES[2])
    third = update(db, settings, server)
    assert third.status == "no_changes"
    assert {s["status"] for s in third.sources.values()} == {"unchanged"}
    assert counts(db) == after

    # Cricsheet rebuilds the zips (new bytes, same matches): every match file is compared and
    # none is imported again.
    server.publish_archives(DATES[3], stamp=(2026, 11, 2, 3, 0, 0))
    fourth = update(db, settings, server)
    assert fourth.status == "no_changes" and fourth.matches_new == 0
    assert {s["status"] for s in fourth.sources.values() if "status" in s} >= {"changed"}
    assert counts(db) == after
    with db.connect() as conn:
        runs = conn.execute(text("SELECT status FROM data_update_runs ORDER BY id")).scalars()
        assert list(runs) == ["succeeded", "no_changes", "no_changes", "no_changes"]


def test_statistics_matchups_and_similarity_follow_the_update(db, settings, server) -> None:
    app = create_app(make_settings(database_url=settings.database_url.get_secret_value()))
    with TestClient(app) as client:

        def by_format(query: str = "") -> dict[str, dict]:
            body = client.get(f"/api/v1/players/{ABD}/stats{query}").json()
            return {r["format"]: r for r in body["results"]}

        intl_before = by_format()
        assert "ipl" not in intl_before and intl_before  # unfiltered = internationals only
        matchup = f"/api/v1/matchups?batter={ABD}&bowler={BUMRAH}&format=ipl"
        assert client.get(matchup).json()["batting"]["balls_faced"] == 0
        assert update(db, settings, server).status == "succeeded"

        # The new IPL match appears in IPL figures only; international totals are unchanged.
        intl_after = by_format()
        assert "ipl" not in intl_after
        assert {f: r["batting"] for f, r in intl_after.items()} == {
            f: r["batting"] for f, r in intl_before.items()
        }
        assert by_format("?format=ipl")["ipl"]["sample"]["matches"] >= 1
        body = client.get(matchup).json()
        assert (body["batting"]["runs"], body["batting"]["balls_faced"]) == (27, 8)
        assert body["sample"]["super_over_deliveries_excluded"] == 4
        similar = client.get(f"/api/v1/players/{BUMRAH}/similar", params={"format": "ipl"})
        assert similar.status_code == 200 and similar.json()["features_stale"] is False


def test_check_only_reports_changes_without_importing(db, settings, server) -> None:
    before = counts(db)
    result = update(db, settings, server, check_only=True)
    assert result.status == "completed_with_warnings"
    assert "check only" in result.warnings[0]
    assert counts(db) == before
    # The changed archives were not processed, so the next normal run still imports them.
    assert update(db, settings, server).matches_new == 2


# --- changed source files ------------------------------------------------------------------------


def test_changed_source_files_are_recorded_not_applied(db, settings, server) -> None:
    def add_runs(data):
        delivery = data["innings"][0]["overs"][0]["deliveries"][0]
        delivery["runs"]["batter"] += 4
        delivery["runs"]["total"] += 4

    server.publish_archives(
        DATES[1],
        tests_male_json=revised_tests(add_runs),
    )
    with db.connect() as conn:
        match_id = conn.execute(select(Match.id).where(Match.source_match_id == CHANGED)).scalar()
        fingerprint_before = match_fingerprint(conn, match_id)
        sha_before = conn.execute(select(Match.content_sha256).where(Match.id == match_id)).scalar()

    result = update(db, settings, server)
    assert result.status == "completed_with_warnings"
    assert result.matches_new == 2 and result.matches_changed == 1
    assert any("await" in w for w in result.warnings)
    with db.connect() as conn:  # the imported match is untouched
        assert match_fingerprint(conn, match_id) == fingerprint_before
        stored = select(Match.content_sha256).where(Match.id == match_id)
        assert conn.execute(stored).scalar() == sha_before
    [change] = list_changes(db)
    assert change["source_match_id"] == CHANGED and change["status"] == "pending"
    assert change["material"] is True and change["old_sha256"] == sha_before
    runs = change["differences"]["innings1.runs"]
    assert runs["new"] == runs["old"] + 4

    # The same version seen again (in a rebuilt zip) is not recorded twice.
    server.publish_archives(
        DATES[2],
        stamp=(2026, 11, 1, 3, 0, 0),
        tests_male_json=revised_tests(add_runs),
    )
    again = update(db, settings, server)
    assert again.matches_changed == 1 and len(list_changes(db, include_decided=True)) == 1

    dismiss_change(db, change["id"], "test admin", "verified against the scorecard")
    assert list_changes(db) == []
    with pytest.raises(ChangeError, match="already dismissed"):
        dismiss_change(db, change["id"], "test admin", None)
    server.publish_archives(
        DATES[3],
        stamp=(2026, 11, 2, 3, 0, 0),
        tests_male_json=revised_tests(add_runs),
    )
    quiet = update(db, settings, server)
    assert quiet.status == "no_changes" and quiet.matches_changed == 0  # dismissed stays so
    assert len(list_changes(db, include_decided=True)) == 1


def test_metadata_only_changes_are_marked_not_material(db, settings, server) -> None:
    def bump_revision(data):
        data["meta"]["revision"] = data["meta"].get("revision", 1) + 1

    server.publish_archives(
        DATES[1],
        tests_male_json=members_of(
            "tests_male_json", replace={CHANGED: revised(CHANGED, bump_revision)}
        ),
    )
    update(db, settings, server)
    [change] = list_changes(db)
    assert change["material"] is False
    assert change["differences"] == {"note": "only file metadata changed"}


def test_an_approved_change_is_reimported_transactionally(db, settings, server) -> None:
    def add_runs(data):
        delivery = data["innings"][0]["overs"][0]["deliveries"][0]
        delivery["runs"]["batter"] += 4
        delivery["runs"]["total"] += 4

    new_bytes = revised(CHANGED, add_runs)
    server.publish_archives(
        DATES[1], tests_male_json=members_of("tests_male_json", replace={CHANGED: new_bytes})
    )
    update(db, settings, server)
    [change] = list_changes(db)
    before = counts(db)
    fetch = downloader_for(settings, server)
    done = apply_change(db, settings, change["id"], "test admin", "confirmed", downloader=fetch)
    assert counts(db) == before  # replaced in place: no duplicate match, innings or deliveries
    with db.connect() as conn:
        row = conn.execute(
            text(
                "SELECT content_sha256, last_import_run_id FROM matches WHERE source_match_id = :m"
            ),
            {"m": CHANGED},
        ).one()
        decided = conn.execute(
            text("SELECT status, decided_by, applied_import_run_id FROM source_match_changes")
        ).one()
    assert row.content_sha256 == change["new_sha256"]
    assert row.last_import_run_id == done["import_run_id"]
    assert tuple(decided) == ("applied", "test admin", done["import_run_id"])
    # A decision is final: the same change cannot be applied twice.
    with pytest.raises(ChangeError, match="already applied"):
        apply_change(db, settings, change["id"], "x", None, downloader=fetch)


# --- failures ------------------------------------------------------------------------------------


def test_invalid_archives_are_rejected_and_nothing_is_imported(db, settings, server) -> None:
    before = counts(db)
    server.publish("downloads/tests_male_json.zip", b"PK\x03\x04 not really a zip", DATES[2])
    result = update(db, settings, server)
    assert result.status == "failed" and "download of tests_male_json.zip failed" in result.error
    assert counts(db) == before

    server.publish(
        "downloads/tests_male_json.zip",
        archive_bytes("tests_male_json", members_of("tests_male_json"), licence=False),
        DATES[2],
    )
    result = update(db, settings, server)
    assert result.status == "failed" and "LICENSE" in result.error
    assert counts(db) == before


def test_transient_failures_are_retried_and_permanent_ones_reported(db, settings, server) -> None:
    server.failures["downloads/odis_male_json.zip"] = [OSError("connection reset"), 503]
    result = update(db, settings, server)
    assert result.status == "succeeded", result.error

    server.publish_archives(DATES[2])
    server.failures["downloads/ipl_male_json.zip"] = [503, 503, 503]
    before = counts(db)
    failed = update(db, settings, server)
    assert failed.status == "failed" and "failed after 3 attempts" in failed.error
    assert counts(db) == before


def test_failed_checks_roll_back_the_whole_import(db, settings, server, monkeypatch) -> None:
    real = update_module.reconcile

    def broken(conn, match_ids):
        report = real(conn, match_ids=match_ids)
        report.checks["balls"].failed += 1
        return report

    monkeypatch.setattr(update_module, "reconcile", broken)
    before = counts(db)
    imports_before = scalar(db, "SELECT count(*) FROM import_runs")
    result = update(db, settings, server)
    assert result.status == "failed" and "nothing was imported" in result.error
    assert result.reconciliation["internal_failures"] == 1
    assert counts(db) == before
    assert scalar(db, "SELECT count(*) FROM import_runs") == imports_before
    # The failure is recorded, and the next run (checks fixed) imports normally.
    monkeypatch.setattr(update_module, "reconcile", real)
    assert update(db, settings, server).matches_new == 2


class ProcessKilled(BaseException):
    """Stands in for the process being killed mid-import."""


def test_an_interrupted_run_leaves_no_partial_data_and_is_recovered(
    db, settings, server, monkeypatch
) -> None:
    before = counts(db)
    original = update_module.MatchLoader.load
    calls = {"n": 0}

    def load_then_die(self, match, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise ProcessKilled
        return original(self, match, **kwargs)

    monkeypatch.setattr(update_module.MatchLoader, "load", load_then_die)
    with pytest.raises(ProcessKilled):
        update(db, settings, server)
    assert counts(db) == before  # the first new match was rolled back with the rest
    assert scalar(db, "SELECT status FROM data_update_runs") == "running"

    monkeypatch.setattr(update_module.MatchLoader, "load", original)
    result = update(db, settings, server)
    assert result.status == "succeeded" and result.matches_new == 2
    with db.connect() as conn:
        statuses = list(
            conn.execute(text("SELECT status FROM data_update_runs ORDER BY id")).scalars()
        )
    assert statuses == ["abandoned", "succeeded"]


def test_overlapping_runs_are_refused(db, settings, server) -> None:
    with db.connect() as holder:
        assert holder.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar()
        holder.commit()
        assert update_status(db)["running"] is True
        with pytest.raises(UpdateBusy):
            update(db, settings, server)
        holder.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
        holder.commit()
    assert scalar(db, "SELECT count(*) FROM data_update_runs") == 0
    assert update(db, settings, server).status == "succeeded"


def test_time_limit_stops_the_run_without_partial_data(db, settings, server) -> None:
    ticks = iter(range(0, 10_000, 100))
    before = counts(db)
    opts = UpdateOptions(formats=list(MatchFormat), timeout_minutes=1)
    result = run_update(
        db, settings, opts, downloader=downloader_for(settings, server), clock=lambda: next(ticks)
    )
    assert result.status == "failed" and "time limit" in result.error
    assert counts(db) == before


# --- status and schedule -------------------------------------------------------------------------


def test_status_reports_history_and_pending_work(db, settings, server) -> None:
    assert update_status(db)["last_attempt"] is None
    update(db, settings, server)
    server.publish("downloads/odis_male_json.zip", b"broken", DATES[2])
    update(db, settings, server)
    status = update_status(db)
    assert status["last_attempt"]["status"] == "failed"
    assert status["last_success"]["matches_new"] == 2
    assert status["last_import"]["reconciliation"]["internal_failures"] == 0
    assert status["recent_failures"][0]["error_message"]
    assert status["matches_added_last_30_days"] == 2
    assert status["running"] is False and status["pending_source_changes"] == 0
    assert status["source_versions"]["tests"]["last_modified"] == DATES[1]
