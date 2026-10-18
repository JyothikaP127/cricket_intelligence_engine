"""Similarity build, API and historical coverage against real fixtures in TEST_DATABASE_URL."""

import re
from collections.abc import Iterator
from datetime import date

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, pool, text

from app.core.config import BACKEND_DIR
from app.ingest.pipeline import Selection, run_import
from app.ingest.sources import MatchFormat
from app.main import create_app
from app.services.similarity.build import build_all, build_format
from app.services.similarity.model import MINIMUMS, Minimums
from app.services.stats import StatsFilter, StatsService
from tests.conftest import make_settings
from tests.ingest_support import build_raw_dir

pytestmark = pytest.mark.db

KOHLI = "ba607b88"  # one Test in the fixtures: never eligible
AGBOMADZIE = "b38a9f73"  # batted and bowled in two fixture T20Is
TINY = Minimums(innings=1, batting_balls=1, dismissals=1, bowling_balls=1, wickets=1)
FEATURE_SQL = "SELECT * FROM player_format_features ORDER BY format, person_id"


@pytest.fixture(scope="module")
def engine(test_database_url: str, tmp_path_factory) -> Iterator[Engine]:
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
    raw = build_raw_dir(tmp_path_factory.mktemp("raw"), include_extra=True)
    run_import(eng, raw, Selection(list(MatchFormat), date(2000, 1, 1), None))
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def client(engine: Engine, test_database_url: str) -> Iterator[TestClient]:
    app = create_app(make_settings(database_url=test_database_url))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def tiny_minimums(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixture set has only a few matches per player; lower the floors for API tests."""
    for fmt in MINIMUMS:
        monkeypatch.setitem(MINIMUMS, fmt, TINY)


def rows(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(FEATURE_SQL)).mappings()]


def test_build_matches_statistics_engine_for_every_player(engine: Engine) -> None:
    results = build_all(engine)
    assert {r.format for r in results} == {"TEST", "ODI", "T20I", "IPL"}
    stored = rows(engine)
    assert stored
    with engine.connect() as conn:
        service = StatsService(conn)
        for row in stored:
            stats = service.player_stats(
                row["person_id"], StatsFilter(format=MatchFormat(row["format"]))
            )
            assert row["matches"] == stats.matches, row
            assert row["bat_innings"] == stats.batting.innings
            assert row["bat_runs"] == stats.batting.runs
            assert row["bat_balls"] == stats.batting.balls_faced
            assert row["bat_dismissals"] == stats.batting.dismissals
            assert (row["bat_fours"], row["bat_sixes"], row["bat_dots"]) == (
                stats.batting.fours,
                stats.batting.sixes,
                stats.batting.dots,
            )
            assert row["bowl_legal_balls"] == stats.bowling.legal_balls
            assert row["bowl_runs"] == stats.bowling.runs_conceded
            assert row["bowl_wickets"] == stats.bowling.wickets
            assert row["bowl_dots"] == stats.bowling.dots
            assert row["catches"] == stats.fielding.catches
            assert row["stumpings"] == stats.fielding.stumpings
            assert row["run_out_involvements"] == stats.fielding.run_out_involvements
            assert row["first_match_date"] == stats.first_match_date


def test_rebuild_is_idempotent_and_records_the_build(engine: Engine) -> None:
    build_all(engine)
    before = rows(engine)
    result = build_format(engine, MatchFormat.T20I)
    assert rows(engine) == before
    with engine.connect() as conn:
        build = conn.execute(
            text("SELECT matches, players FROM similarity_builds WHERE format = 'T20I'")
        ).one()
        matches = conn.execute(
            text("SELECT count(*) FROM matches WHERE format = 'T20I'")
        ).scalar_one()
    assert build.matches == matches == result.matches
    assert build.players == result.players


def test_similar_players_response(client: TestClient, engine: Engine, tiny_minimums) -> None:
    build_all(engine)
    r = client.get(f"/api/v1/players/{AGBOMADZIE}/similar", params={"format": "t20i", "limit": 3})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["player"] == {"id": AGBOMADZIE, "name": "OH Agbomadzie"}
    assert body["format"] == "t20i" and body["profile"] == "batting" and body["eligible"]
    assert 0 < len(body["results"]) <= 3
    assert body["features_stale"] is False
    assert "not a prediction" in body["interpretation"]
    first = body["results"][0]
    assert first["rank"] == 1 and first["player"]["id"] != AGBOMADZIE
    assert 0 < first["similarity_score"] <= 100
    assert first["explanation"].startswith("Closest on")
    assert {m["key"] for m in first["metrics"]} >= set(first["closest_metrics"])
    scores = [x["rms_difference"] for x in body["results"]]
    assert scores == sorted(scores)
    # Deterministic for the same data and settings.
    again = client.get(
        f"/api/v1/players/{AGBOMADZIE}/similar", params={"format": "t20i", "limit": 3}
    )
    assert again.json()["results"] == body["results"]
    assert set(body["available_profiles"]) == {"batting", "bowling", "allround"}
    # Bowling profile pools only players who bowled.
    bowl = client.get(
        f"/api/v1/players/{AGBOMADZIE}/similar", params={"format": "t20i", "profile": "bowling"}
    ).json()
    for res in bowl["results"]:
        assert res["sample"]["legal_balls_bowled"] > 0


def test_ineligible_player_gets_reasons_not_fake_results(client: TestClient, engine: Engine):
    build_all(engine)
    body = client.get(f"/api/v1/players/{KOHLI}/similar", params={"format": "test"}).json()
    assert body["eligible"] is False
    assert body["results"] == []
    assert any("minimum" in reason for reason in body["reasons"])
    assert body["available_profiles"] == []


@pytest.mark.parametrize(
    ("params", "status", "code"),
    [
        ({}, 422, "validation_error"),  # format is required
        ({"format": "odi", "limit": 0}, 422, "validation_error"),
        ({"format": "odi", "limit": 26}, 422, "validation_error"),
        ({"format": "odi", "profile": "keeper"}, 422, "validation_error"),
        ({"format": "odi", "min_innings": 3}, 422, "invalid_filter"),
        ({"format": "odi", "colour": "red"}, 422, "unknown_parameter"),
    ],
)
def test_similar_validation(client: TestClient, engine: Engine, params, status, code) -> None:
    r = client.get(f"/api/v1/players/{KOHLI}/similar", params=params)
    assert r.status_code == status, r.text
    assert r.json()["error"]["code"] == code


def test_unknown_player_and_unbuilt_features(client: TestClient, engine: Engine) -> None:
    build_all(engine)
    r = client.get("/api/v1/players/ffffffff/similar", params={"format": "odi"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "player_not_found"
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM similarity_builds WHERE format = 'ODI'"))
    r = client.get(f"/api/v1/players/{KOHLI}/similar", params={"format": "odi"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "similarity_unavailable"
    build_format(engine, MatchFormat.ODI)


def test_stale_flag_after_matches_change(client: TestClient, engine: Engine) -> None:
    build_all(engine)
    with engine.begin() as conn:
        conn.execute(text("UPDATE similarity_builds SET matches = matches - 1 WHERE format='ODI'"))
    body = client.get(f"/api/v1/players/{KOHLI}/similar", params={"format": "odi"}).json()
    assert body["features_stale"] is True
    build_format(engine, MatchFormat.ODI)


def test_coverage_reports_target_and_actual_dates_per_format(client: TestClient) -> None:
    cov = client.get("/api/v1/coverage").json()["coverage"]
    assert cov["requested_from"] == "2000-01-01"
    firsts = {d["format"]: d["first_match_date"] for d in cov["dataset"]}
    assert firsts == {
        "test": "2009-02-13",
        "odi": "2016-06-19",
        "t20i": "2018-07-29",
        "ipl": "2008-04-18",
    }
    later_note = next(n for n in cov["notes"] if "requested from 2000-01-01" in n)
    assert "Tests (2009-02-13)" in later_note and "T20Is (2018-07-29)" in later_note
    assert "IPL" not in later_note  # the IPL began in 2008: not a coverage gap
    assert any(n.startswith("IPL: 3 matches from the first season (2008)") for n in cov["notes"])
    # No leftover claim that coverage starts in 2023 (the old local import range).
    assert not any(re.search(r"from 2023|2023 onward", n) for n in cov["notes"])


@pytest.mark.parametrize(
    ("fmt", "date_to", "expected"),
    [("test", "2010-12-31", 1), ("odi", "2016-12-31", 1), ("t20i", "2019-12-31", 2)],
)
def test_historical_date_filters_per_format(
    client: TestClient, fmt: str, date_to: str, expected: int
) -> None:
    body = client.get(
        "/api/v1/matches", params={"format": fmt, "from": "2000-01-01", "to": date_to}
    ).json()
    assert body["pagination"]["total"] == expected
    assert all(m["start_date"] <= date_to for m in body["items"])


def test_saved_comparison_with_an_older_date_range(client: TestClient) -> None:
    strauss, gayle = "b68d14a9", "db584dad"  # both played the 2009 Test fixture (352662)
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "history@example.com", "password": "Bat-and-ball-2009!"},
    )
    assert r.status_code == 201, r.text
    headers = {"X-CSRF-Token": r.json()["csrf_token"]}
    config = {
        "title": "West Indies v England 2009",
        "player_a": strauss,
        "player_b": gayle,
        "format": "test",
        "from": "2009-01-01",
        "to": "2009-12-31",
    }
    saved = client.post("/api/v1/me/comparisons", json=config, headers=headers)
    assert saved.status_code == 201, saved.text
    body = client.get(f"/api/v1/me/comparisons/{saved.json()['id']}/result").json()
    assert body["result"]["filters"]["from"] == "2009-01-01"
    assert body["result"]["filters"]["to"] == "2009-12-31"
    samples = [side["sample"] for side in body["result"]["players"]]
    assert [s["matches"] for s in samples] == [1, 1]
    assert all(s["first_match_date"] == "2009-02-13" for s in samples)


def test_an_ipl_only_full_history_import_keeps_the_international_target(
    client: TestClient, engine: Engine, tmp_path
) -> None:
    """Production imports the IPL with --all-dates (no lower bound). That run must not erase the
    international import target (it did before this was fixed, hiding the coverage note)."""
    _, stats = run_import(engine, build_raw_dir(tmp_path), Selection([MatchFormat.IPL], None, None))
    assert sum(stats.selected.values()) == 3  # the run selected matches, without a lower bound
    cov = client.get("/api/v1/coverage").json()["coverage"]
    assert cov["requested_from"] == "2000-01-01"
    assert any("requested from 2000-01-01" in n for n in cov["notes"])
