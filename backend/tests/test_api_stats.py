"""Statistics API (v1) against real Cricsheet fixtures in the PostgreSQL test database."""

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event, pool, text

from app.api.v1 import compare as compare_module
from app.core.config import BACKEND_DIR
from app.ingest.pipeline import Selection, run_import
from app.ingest.sources import MatchFormat
from app.main import create_app
from app.services.stats import StatsFilter, StatsService
from app.services.stats.service import StatsService as ServiceClass
from tests.conftest import make_settings
from tests.ingest_support import EXTRA_FIXTURE_IDS, FIXTURE_IDS, build_raw_dir, load_fixture

pytestmark = pytest.mark.db

ALL_IDS = [m for ids in (*FIXTURE_IDS.values(), *EXTRA_FIXTURE_IDS.values()) for m in ids]
IPL_IDS = FIXTURE_IDS["ipl_male_json"]
INTERNATIONAL_IDS = [m for m in ALL_IDS if m not in IPL_IDS]
KOHLI = "ba607b88"


def person(source_id: str, name: str) -> str:
    return load_fixture(source_id)["info"]["registry"]["people"][name]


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
    _, stats = run_import(eng, raw, Selection(list(MatchFormat), None, None))
    assert stats.loaded["inserted"] == len(ALL_IDS)
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def client(engine: Engine, test_database_url: str) -> Iterator[TestClient]:
    app = create_app(make_settings(database_url=test_database_url))
    with TestClient(app) as test_client:
        yield test_client


def team_id(engine: Engine, name: str) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT id FROM teams WHERE name = :n"), {"n": name}).scalar_one()


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def error(response, status: int, code: str):
    assert response.status_code == status, response.text
    body = response.json()["error"]
    assert body["code"] == code
    assert body["request_id"] == response.headers["x-request-id"]
    return body


# --- search and profile --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("q", "matched_on", "quality"),
    [
        ("Virat Kohli", "alias", "exact"),  # full name from names.csv
        ("virat kohli", "alias", "exact"),  # case-insensitive
        ("V Kohli", "alias", "exact"),  # short (scorecard) name
        ("Kohli", "alias", "prefix"),
        (KOHLI, "id", "exact"),  # stable Cricsheet ID
        ("253802", "identifier", "exact"),  # Cricinfo ID
    ],
)
def test_player_search(client: TestClient, q: str, matched_on: str, quality: str) -> None:
    body = ok(client.get("/api/v1/players", params={"q": q}))
    top = body["items"][0]
    assert top["id"] == KOHLI and top["unique_name"] == "V Kohli"
    assert (top["matched_on"], top["match_quality"]) == (matched_on, quality)
    # Kohli: one Test and two IPL matches in the fixtures (formats in fixed order).
    assert top["formats"] == ["test", "ipl"] and top["matches"] == 3
    assert body["source"]["name"] == "Cricsheet"


def test_search_pagination_and_validation(client: TestClient) -> None:
    first = ok(client.get("/api/v1/players", params={"q": "an", "page_size": 2}))
    second = ok(client.get("/api/v1/players", params={"q": "an", "page_size": 2, "page": 2}))
    assert first["pagination"]["total"] > 4 and first["pagination"]["has_next"]
    assert {i["id"] for i in first["items"]}.isdisjoint({i["id"] for i in second["items"]})
    beyond = ok(client.get("/api/v1/players", params={"q": "an", "page": 9999}))
    assert beyond["items"] == [] and beyond["pagination"]["total"] == first["pagination"]["total"]
    assert ok(client.get("/api/v1/players", params={"q": "zzqqxx"}))["pagination"]["total"] == 0
    error(client.get("/api/v1/players", params={"q": "a"}), 422, "validation_error")
    error(client.get("/api/v1/players", params={"q": "  "}), 422, "invalid_query")
    error(
        client.get("/api/v1/players", params={"q": "ab", "page_size": 101}), 422, "validation_error"
    )
    error(client.get("/api/v1/players", params={"q": "ab", "page": 0}), 422, "validation_error")


def test_player_photos_are_attached_by_id_and_null_otherwise(
    client: TestClient, monkeypatch
) -> None:
    from app.services import photos

    entry = {
        "thumbnail_url": "https://upload.wikimedia.org/kohli.jpg",
        "file_page_url": "https://commons.wikimedia.org/wiki/File:Kohli.jpg",
        "author": "Photographer",
        "license": "CC BY-SA 4.0",
        "license_url": None,
        "wikidata_id": "Q213854",
    }
    monkeypatch.setattr(photos, "_photos", lambda: {KOHLI: entry})
    expected = {**entry, "source": "Wikimedia Commons"}
    search = ok(client.get("/api/v1/players", params={"q": "Kohli"}))
    assert search["items"][0]["photo"] == expected
    assert ok(client.get(f"/api/v1/players/{KOHLI}"))["photo"] == expected
    others = ok(client.get("/api/v1/players", params={"q": "an"}))["items"]
    assert others and all(i["photo"] is None for i in others if i["id"] != KOHLI)


def test_player_profile(client: TestClient) -> None:
    body = ok(client.get(f"/api/v1/players/{KOHLI}"))
    assert body["unique_name"] == "V Kohli" and "Virat Kohli" in body["aliases"]
    assert body["identifiers"]["cricinfo"] == "253802"
    test, ipl = body["formats"]
    assert test == {
        "format": "test",
        "matches": 1,
        "first_match_date": "2024-01-03",
        "last_match_date": "2024-01-03",
        "teams": ["India"],
        "team_refs": [{"id": test["team_refs"][0]["id"], "name": "India"}],
    }
    assert (ipl["format"], ipl["matches"], ipl["teams"]) == (
        "ipl",
        2,
        ["Royal Challengers Bangalore"],
    )
    notes = " ".join(body["coverage"]["notes"])
    assert "not complete career records" in notes and "Afghanistan" in notes
    assert {d["format"] for d in body["coverage"]["dataset"]} == {"test", "odi", "t20i", "ipl"}


def test_unknown_and_invalid_ids(client: TestClient) -> None:
    for path in (
        "",
        "/stats?format=odi",
        "/matches",
        "/form?format=odi",
        "/splits/year?format=odi",
    ):
        error(client.get(f"/api/v1/players/ffffffff{path}"), 404, "player_not_found")
    error(client.get("/api/v1/players/NOT-AN-ID"), 422, "validation_error")
    error(client.get("/api/v1/matches/999999999"), 404, "match_not_found")
    error(client.get("/api/v1/matches/abc"), 422, "validation_error")


# --- statistics ----------------------------------------------------------------------------------


def test_stats_per_format_single_and_combined(client: TestClient, engine: Engine) -> None:
    shakib = person("1384429", "Shakib Al Hasan")
    per_format = ok(client.get(f"/api/v1/players/{shakib}/stats"))
    assert [r["format"] for r in per_format["results"]] == ["test", "odi", "t20i"]
    assert per_format["filters"]["format"] == "all" and not per_format["filters"]["combined"]

    odi = ok(client.get(f"/api/v1/players/{shakib}/stats", params={"format": "odi"}))
    (result,) = odi["results"]
    with engine.connect() as conn:
        expected = StatsService(conn).player_stats(shakib, StatsFilter(format=MatchFormat.ODI))
    assert result["batting"]["runs"] == expected.batting.runs
    assert result["bowling"]["wickets"] == expected.bowling.wickets
    assert result["bowling"]["economy"] == pytest.approx(expected.bowling.economy)
    assert result["sample"]["matches"] == expected.matches == 1

    combined = ok(client.get(f"/api/v1/players/{shakib}/stats", params={"combined": "true"}))
    assert combined["results"][0]["format"] == "all" and combined["filters"]["combined"]
    error(
        client.get(f"/api/v1/players/{shakib}/stats", params={"combined": "true", "format": "odi"}),
        422,
        "invalid_filter",
    )


def test_zero_denominators_and_missing_data_are_null(client: TestClient) -> None:
    body = ok(client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "t20i"}))
    (result,) = body["results"]
    assert result["sample"] == {
        "matches": 0,
        "batting_innings": 0,
        "bowling_innings": 0,
        "first_match_date": None,
        "last_match_date": None,
    }
    for key in ("average", "strike_rate", "highest_score", "dot_ball_percentage"):
        assert result["batting"][key] is None
    for key in ("average", "economy", "strike_rate", "best_innings_wickets"):
        assert result["bowling"][key] is None
    assert result["batting"]["runs"] == 0 and result["bowling"]["overs"] == "0.0"


def test_date_filters_and_invalid_ranges(client: TestClient) -> None:
    inside = ok(
        client.get(
            f"/api/v1/players/{KOHLI}/stats",
            params={"format": "test", "from": "2024-01-03", "to": "2024-01-03"},
        )
    )
    outside = ok(
        client.get(
            f"/api/v1/players/{KOHLI}/stats", params={"format": "test", "from": "2024-01-04"}
        )
    )
    assert inside["results"][0]["sample"]["matches"] == 1
    assert outside["results"][0]["sample"]["matches"] == 0
    assert inside["filters"]["from"] == "2024-01-03" and inside["filters"]["to"] == "2024-01-03"
    error(
        client.get(
            f"/api/v1/players/{KOHLI}/stats",
            params={"format": "test", "from": "2024-02-01", "to": "2024-01-01"},
        ),
        422,
        "invalid_date_range",
    )
    error(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"from": "2024-13-01"}),
        422,
        "validation_error",
    )
    error(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "T20"}),
        422,
        "validation_error",
    )


def test_opponent_and_venue_filters(client: TestClient, engine: Engine) -> None:
    sa = team_id(engine, "South Africa")
    body = ok(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "test", "opponent": sa})
    )
    assert body["filters"]["opponent"] == {"id": sa, "name": "South Africa"}
    assert body["results"][0]["batting"]["innings"] == 2
    assert body["results"][0]["team_record"]["won"] == 1  # head-to-head: India won the Test
    india = team_id(engine, "India")
    own = ok(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "test", "opponent": india})
    )
    assert own["results"][0]["sample"]["matches"] == 0  # cannot play against his own team
    error(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "test", "opponent": 999999}),
        422,
        "unknown_team",
    )
    error(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "test", "venue": 999999}),
        422,
        "unknown_venue",
    )


# --- splits, history, form -----------------------------------------------------------------------


def test_splits(client: TestClient, engine: Engine) -> None:
    shakib = person("1384429", "Shakib Al Hasan")
    base = ok(client.get(f"/api/v1/players/{shakib}/stats", params={"format": "odi"}))["results"][0]
    opp = ok(client.get(f"/api/v1/players/{shakib}/splits/opponent", params={"format": "odi"}))
    assert [(r["label"], r["bowling"]["wickets"]) for r in opp["rows"]] == [
        ("Sri Lanka", base["bowling"]["wickets"])
    ]
    venue = ok(client.get(f"/api/v1/players/{shakib}/splits/venue", params={"format": "odi"}))
    assert len(venue["rows"]) == 1 and "Delhi" in venue["rows"][0]["label"]
    innings = ok(client.get(f"/api/v1/players/{shakib}/splits/innings", params={"format": "odi"}))
    assert {r["key"] for r in innings["rows"]} == {1, 2}  # bowled in 1st, batted in 2nd
    phase = ok(client.get(f"/api/v1/players/{shakib}/splits/phase", params={"format": "odi"}))
    assert phase["available"] and [r["key"] for r in phase["rows"]] == [
        "powerplay",
        "middle",
        "death",
    ]
    assert sum(r["bowling"]["legal_balls"] for r in phase["rows"]) == base["bowling"]["legal_balls"]
    assert sum(r["batting"]["runs"] for r in phase["rows"]) == base["batting"]["runs"]
    test_phase = ok(client.get(f"/api/v1/players/{KOHLI}/splits/phase", params={"format": "test"}))
    assert not test_phase["available"] and test_phase["rows"] == [] and test_phase["note"]
    error(client.get(f"/api/v1/players/{KOHLI}/splits/phase"), 422, "format_required")
    error(
        client.get(f"/api/v1/players/{KOHLI}/splits/season", params={"format": "test"}),
        422,
        "validation_error",
    )


def _multi_match_player() -> tuple[str, str]:
    """A player in two T20I fixtures (2019 and 2024), to test ordering and paging."""
    counts: dict[str, list[str]] = {}
    for source_id in FIXTURE_IDS["t20s_male_json"] + EXTRA_FIXTURE_IDS["t20s_male_json"]:
        info = load_fixture(source_id)["info"]
        for players in info["players"].values():
            for name in players:
                counts.setdefault(info["registry"]["people"][name], []).append(info["dates"][0])
    pid, dates = max(counts.items(), key=lambda kv: len(kv[1]))
    assert len(dates) >= 2
    return pid, sorted(dates)


def test_match_history_pagination_and_order(client: TestClient) -> None:
    pid, dates = _multi_match_player()
    newest = ok(
        client.get(f"/api/v1/players/{pid}/matches", params={"format": "t20i", "page_size": 1})
    )
    assert newest["pagination"]["total"] == len(dates)
    assert [i["start_date"] for i in newest["items"]] == sorted(dates, reverse=True)[:1]
    assert newest["pagination"]["has_next"] and newest["pagination"]["total_pages"] == len(dates)
    page2 = ok(
        client.get(
            f"/api/v1/players/{pid}/matches", params={"format": "t20i", "page_size": 1, "page": 2}
        )
    )
    assert {i["match_id"] for i in page2["items"]}.isdisjoint(
        {i["match_id"] for i in newest["items"]}
    )
    oldest = ok(
        client.get(
            f"/api/v1/players/{pid}/matches",
            params={"format": "t20i", "order": "oldest_first", "page_size": 100},
        )
    )
    assert [i["start_date"] for i in oldest["items"]] == dates
    for item in oldest["items"]:
        assert item["did_not_bat"] == (item["batting"] == [])
        assert item["format"] == "t20i" and item["team"]["name"] and item["opponent"]["name"]
    error(
        client.get(f"/api/v1/players/{pid}/matches", params={"order": "random"}),
        422,
        "validation_error",
    )


def test_recent_form_ordering_and_limits(client: TestClient) -> None:
    pid, dates = _multi_match_player()
    body = ok(client.get(f"/api/v1/players/{pid}/form", params={"format": "t20i", "limit": 1}))
    assert body["order"] == "oldest_first" and body["limit"] == 1
    assert [i["start_date"] for i in body["items"]] == dates[-1:]  # the most recent match
    everything = ok(
        client.get(f"/api/v1/players/{pid}/form", params={"format": "t20i", "limit": 50})
    )
    assert [i["start_date"] for i in everything["items"]] == dates
    for bad in (0, 51):
        error(
            client.get(f"/api/v1/players/{pid}/form", params={"format": "t20i", "limit": bad}),
            422,
            "validation_error",
        )
    error(client.get(f"/api/v1/players/{pid}/form"), 422, "validation_error")  # format required
    error(
        client.get(f"/api/v1/players/{pid}/form", params={"format": "t20i", "innings": 1}),
        422,
        "unknown_parameter",
    )


# --- comparison ----------------------------------------------------------------------------------

MARKRAM = ("1387604", "AK Markram")


def test_comparison_uses_identical_shared_filters(client: TestClient, engine: Engine) -> None:
    markram = person(*MARKRAM)
    params = {"player_a": KOHLI, "player_b": markram, "format": "test"}
    body = ok(client.get("/api/v1/compare", params=params))
    assert body["filters"]["format"] == "test" and body["filters"]["phase"] is None
    a, b = body["players"]
    assert (a["player"]["id"], b["player"]["id"]) == (KOHLI, markram)
    # Each side equals that player's own /stats under the same filters.
    for side in (a, b):
        own = ok(
            client.get(f"/api/v1/players/{side['player']['id']}/stats", params={"format": "test"})
        )["results"][0]
        assert side["batting"] == own["batting"] and side["bowling"] == own["bowling"]
        assert side["sample"] == own["sample"]

    # Changing one shared filter changes both sides consistently.
    later = ok(client.get("/api/v1/compare", params={**params, "from": "2024-01-04"}))
    assert later["filters"]["from"] == "2024-01-04"
    for side in later["players"]:
        assert side["sample"]["matches"] == 0 and side["batting"]["average"] is None
    assert len(later["notes"]) == 2  # both players: no qualifying matches


def test_comparison_passes_one_filter_object_to_both_players(
    client: TestClient, monkeypatch
) -> None:
    seen = []
    original = ServiceClass._comparison_side

    def spy(self, player_id, flt, phase):
        seen.append((player_id, flt, phase))
        return original(self, player_id, flt, phase)

    monkeypatch.setattr(ServiceClass, "_comparison_side", spy)
    ok(
        client.get(
            "/api/v1/compare",
            params={
                "player_a": KOHLI,
                "player_b": person(*MARKRAM),
                "format": "test",
                "from": "2024-01-01",
                "to": "2024-12-31",
                "innings": 2,
            },
        )
    )
    assert len(seen) == 2
    (pa, fa, phase_a), (pb, fb, phase_b) = seen
    assert pa != pb and fa is fb and phase_a == phase_b
    assert fa == StatsFilter(
        format=MatchFormat.TEST, date_from=fa.date_from, date_to=fa.date_to, innings_number=2
    )


def test_comparison_rejects_per_player_or_mixed_filters(client: TestClient) -> None:
    base = {"player_a": KOHLI, "player_b": person(*MARKRAM), "format": "test"}
    for extra in (
        {"format_b": "odi"},
        {"from_a": "2024-01-01"},
        {"combined": "true"},
        {"opponent_b": 1},
    ):
        error(client.get("/api/v1/compare", params={**base, **extra}), 422, "unknown_parameter")
    repeated = client.get(
        f"/api/v1/compare?player_a={KOHLI}&player_b={person(*MARKRAM)}&format=test&format=odi"
    )
    error(repeated, 422, "repeated_parameter")
    error(
        client.get("/api/v1/compare", params={k: v for k, v in base.items() if k != "format"}),
        422,
        "format_required",
    )
    error(
        client.get("/api/v1/compare", params={**base, "phase": "death"}), 422, "phase_not_available"
    )
    error(client.get("/api/v1/compare", params={**base, "player_b": KOHLI}), 422, "same_player")
    error(
        client.get("/api/v1/compare", params={**base, "player_b": "ffffffff"}),
        404,
        "player_not_found",
    )
    error(
        client.get("/api/v1/compare", params={**base, "player_b": "Kohli"}), 422, "validation_error"
    )


def test_comparison_with_different_sample_sizes_and_phase(client: TestClient) -> None:
    pid, dates = _multi_match_player()
    one_match = person("1424761", load_fixture("1424761")["info"]["players"]["Kenya"][0])
    body = ok(
        client.get(
            "/api/v1/compare", params={"player_a": pid, "player_b": one_match, "format": "t20i"}
        )
    )
    samples = [p["sample"]["matches"] for p in body["players"]]
    assert samples[0] == len(dates) and samples[0] > samples[1] >= 1
    phase = ok(
        client.get(
            "/api/v1/compare",
            params={"player_a": pid, "player_b": one_match, "format": "t20i", "phase": "powerplay"},
        )
    )
    assert phase["filters"]["phase"] == "powerplay"
    assert all(p["fielding"] is None for p in phase["players"])
    assert any("phase" in n for n in phase["notes"])


def test_compare_openapi_documents_shared_filters(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    op = spec["paths"]["/api/v1/compare"]["get"]
    names = {p["name"] for p in op["parameters"]}
    assert names == {
        "player_a",
        "player_b",
        "format",
        "from",
        "to",
        "opponent",
        "venue",
        "innings",
        "phase",
        "season",
    }
    assert "shared set of filters" in op["description"]
    assert {
        "/api/v1/players",
        "/api/v1/players/{player_id}/stats",
        "/api/v1/matchups",
        "/api/v1/matches",
        "/api/v1/matches/{match_id}",
    } <= set(spec["paths"])


# --- matchups ------------------------------------------------------------------------------------


def test_batter_v_bowler(client: TestClient, engine: Engine) -> None:
    mathews, shakib = person("1384429", "AD Mathews"), person("1384429", "Shakib Al Hasan")
    body = ok(
        client.get(
            "/api/v1/matchups", params={"batter": mathews, "bowler": shakib, "format": "odi"}
        )
    )
    with engine.connect() as conn:
        expected = StatsService(conn).matchup(mathews, shakib, StatsFilter(format=MatchFormat.ODI))
    assert body["stats"]["balls_faced"] == expected.balls_faced
    assert body["stats"]["runs"] == expected.runs and body["batter"]["name"] == "AD Mathews"
    none = ok(
        client.get(
            "/api/v1/matchups", params={"batter": mathews, "bowler": shakib, "format": "t20i"}
        )
    )
    assert none["stats"]["balls_faced"] == 0 and none["stats"]["strike_rate"] is None
    error(
        client.get(
            "/api/v1/matchups", params={"batter": shakib, "bowler": shakib, "format": "odi"}
        ),
        422,
        "same_player",
    )


# --- matches -------------------------------------------------------------------------------------


def test_match_search_filters_and_stable_paging(client: TestClient, engine: Engine) -> None:
    # Without a format, only international matches are listed (IPL is a separate filter).
    every = ok(client.get("/api/v1/matches", params={"page_size": 100}))
    assert every["pagination"]["total"] == len(INTERNATIONAL_IDS)
    assert "ipl" not in {m["format"] for m in every["items"]}
    dates = [m["start_date"] for m in every["items"]]
    assert dates == sorted(dates, reverse=True)
    pages = [
        ok(client.get("/api/v1/matches", params={"page_size": 5, "page": p}))["items"]
        for p in range(1, 6)
    ]
    ids = [m["id"] for page in pages for m in page]
    assert len(ids) == len(set(ids)) == len(INTERNATIONAL_IDS)
    t20 = ok(client.get("/api/v1/matches", params={"format": "t20i", "page_size": 100}))
    assert {m["format"] for m in t20["items"]} == {"t20i"}
    india = team_id(engine, "India")
    by_team = ok(client.get("/api/v1/matches", params={"team": india}))
    assert [m["id"] for m in by_team["items"]] == ["1387604"]
    season = ok(client.get("/api/v1/matches", params={"season": "2023/24", "format": "test"}))
    assert [m["id"] for m in season["items"]] == ["1387604"]
    dated = ok(client.get("/api/v1/matches", params={"from": "2026-01-01"}))
    assert all(m["start_date"] >= "2026-01-01" for m in dated["items"])
    error(client.get("/api/v1/matches", params={"page_size": 0}), 422, "validation_error")


def test_match_detail_matches_phase4_scorecards(client: TestClient, engine: Engine) -> None:
    body = ok(client.get("/api/v1/matches/1384429"))
    assert body["result"] == "Bangladesh won by 3 wickets" and body["format"] == "odi"
    assert [s["team"]["name"] for s in body["squads"]] == ["Sri Lanka", "Bangladesh"]
    with engine.connect() as conn:
        mid = conn.execute(text("SELECT id FROM matches WHERE source_match_id='1384429'")).scalar()
        cards = StatsService(conn).scorecards([mid])[mid]
    for api_card, card in zip(body["innings"], cards, strict=True):
        assert (api_card["total"], api_card["wickets"], api_card["overs"]) == (
            card.total,
            card.wickets,
            card.overs,
        )
        assert (
            sum(r["runs"] for r in api_card["batting"]) + api_card["extras"]["total"]
            == (api_card["total"])
        )
    mathews = next(
        r for c in body["innings"] for r in c["batting"] if r["player"]["name"] == "AD Mathews"
    )
    assert mathews["dismissal_kind"] == "timed out" and mathews["bowler"] is None
    # Every named fielder (including substitutes outside both squads) has a display name.
    for card in body["innings"]:
        for row in card["batting"]:
            for fielder in row["fielders"]:
                if fielder is not None:
                    assert fielder["name"] != fielder["id"], fielder
    tie = ok(client.get("/api/v1/matches/1187669"))
    assert tie["result"] == "Match tied (England won the super over)"
    assert [c["is_super_over"] for c in tie["innings"]] == [False, False, True, True]


def test_teams_venues_and_coverage(client: TestClient) -> None:
    teams = ok(client.get("/api/v1/teams", params={"q": "india"}))
    assert [t["name"] for t in teams["items"]] == ["India", "Mumbai Indians"]
    ipl_teams = ok(client.get("/api/v1/teams", params={"format": "ipl", "page_size": 100}))
    assert {t["name"] for t in ipl_teams["items"]} == {
        "Chennai Super Kings",
        "Gujarat Titans",
        "Kolkata Knight Riders",
        "Mumbai Indians",
        "Royal Challengers Bangalore",
    }
    assert all(t["formats"] == ["ipl"] for t in ipl_teams["items"])
    venues = ok(client.get("/api/v1/venues", params={"q": "delhi"}))
    assert venues["items"] and venues["pagination"]["total"] >= 1
    cov = ok(client.get("/api/v1/coverage"))
    assert sum(d["matches"] for d in cov["coverage"]["dataset"]) == len(ALL_IDS)
    assert cov["source"]["licence_url"] == "http://opendatacommons.org/licenses/by/1.0/"


# --- behaviour -----------------------------------------------------------------------------------


def test_query_counts_are_bounded(client: TestClient, engine: Engine) -> None:
    """No N+1: statement counts are bounded and do not grow with page size or innings count.
    (Counts can be lower when there is nothing to load, e.g. no wickets on the page.)"""
    statements: list[str] = []
    app_engine = client.app.state.engine

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    def run(url: str, **params) -> int:
        statements.clear()
        ok(client.get(url, params=params))
        return len(statements)

    event.listen(app_engine, "before_cursor_execute", count)
    try:
        pid, _ = _multi_match_player()
        for size in (1, 50):
            assert run(f"/api/v1/players/{pid}/matches", format="t20i", page_size=size) <= 12
        assert run("/api/v1/matches", page_size=100) <= 2
        two_innings = run("/api/v1/matches/1384429")
        four_innings = run("/api/v1/matches/1187669")  # includes two super-over innings
        assert two_innings == four_innings <= 14
        assert run(f"/api/v1/players/{KOHLI}/stats", format="test") <= 12
    finally:
        event.remove(app_engine, "before_cursor_execute", count)


def test_request_id_and_unknown_parameters_everywhere(client: TestClient) -> None:
    r = client.get("/api/v1/matches", params={"colour": "red"}, headers={"X-Request-ID": "req-42"})
    assert error(r, 422, "unknown_parameter")["request_id"] == "req-42"
    error(client.get(f"/api/v1/players/{KOHLI}", params={"x": 1}), 422, "unknown_parameter")


def test_attribution_is_in_every_statistics_response(client: TestClient) -> None:
    for url in (
        f"/api/v1/players/{KOHLI}",
        f"/api/v1/players/{KOHLI}/stats?format=test",
        "/api/v1/matches/1387604",
        "/api/v1/players?q=kohli",
        "/api/v1/coverage",
    ):
        assert "Cricsheet" in ok(client.get(url))["source"]["attribution"]
    assert compare_module.COMPARE_DESCRIPTION


# --- IPL -----------------------------------------------------------------------------------------


def test_ipl_never_enters_international_statistics(client: TestClient) -> None:
    """Kohli has one Test and two IPL matches in the fixtures."""
    per_format = ok(client.get(f"/api/v1/players/{KOHLI}/stats"))
    assert [r["format"] for r in per_format["results"]] == ["test", "odi", "t20i"]
    assert [r["sample"]["matches"] for r in per_format["results"]] == [1, 0, 0]
    combined = ok(client.get(f"/api/v1/players/{KOHLI}/stats", params={"combined": "true"}))
    assert combined["results"][0]["sample"]["matches"] == 1  # the Test only
    history = ok(client.get(f"/api/v1/players/{KOHLI}/matches"))
    assert [m["format"] for m in history["items"]] == ["test"]

    ipl = ok(client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "ipl"}))
    (result,) = ipl["results"]
    assert result["format"] == "ipl" and result["sample"]["matches"] == 2
    ipl_history = ok(client.get(f"/api/v1/players/{KOHLI}/matches", params={"format": "ipl"}))
    assert [m["format"] for m in ipl_history["items"]] == ["ipl", "ipl"]


def test_ipl_season_filter_uses_the_year_played(client: TestClient) -> None:
    # Cricsheet labels the 2020 season "2020/21"; the API names it by the year it was played.
    body = ok(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "ipl", "season": 2020})
    )
    assert body["results"][0]["sample"]["matches"] == 1
    assert body["filters"]["season"] == 2020
    assert (body["filters"]["from"], body["filters"]["to"]) == ("2020-01-01", "2020-12-31")
    matches = ok(client.get("/api/v1/matches", params={"format": "ipl", "season": "2020"}))
    assert [(m["id"], m["season"]) for m in matches["items"]] == [("1216547", "2020")]
    first = ok(client.get("/api/v1/matches", params={"format": "ipl", "season": "2008"}))
    assert [(m["id"], m["season"]) for m in first["items"]] == [("335982", "2008")]

    error(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "t20i", "season": 2020}),
        422,
        "season_requires_ipl",
    )
    error(
        client.get(
            f"/api/v1/players/{KOHLI}/stats",
            params={"format": "ipl", "season": 2020, "from": "2020-01-01"},
        ),
        422,
        "invalid_filter",
    )
    error(
        client.get("/api/v1/matches", params={"format": "ipl", "season": "2020/21"}),
        422,
        "invalid_season",
    )
    error(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "ipl", "season": 2007}),
        422,
        "validation_error",
    )


def test_ipl_team_filter_keeps_only_matches_for_that_franchise(
    client: TestClient, engine: Engine
) -> None:
    rcb = team_id(engine, "Royal Challengers Bangalore")
    mi = team_id(engine, "Mumbai Indians")
    for_rcb = ok(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "ipl", "team": rcb})
    )
    assert for_rcb["results"][0]["sample"]["matches"] == 2
    assert for_rcb["filters"]["team"] == {"id": rcb, "name": "Royal Challengers Bangalore"}
    # Kohli played against Mumbai Indians, never for them.
    for_mi = ok(client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "ipl", "team": mi}))
    assert for_mi["results"][0]["sample"]["matches"] == 0
    against_mi = ok(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "ipl", "opponent": mi})
    )
    assert against_mi["results"][0]["sample"]["matches"] == 1
    error(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"team": rcb}), 422, "format_required"
    )
    error(
        client.get(f"/api/v1/players/{KOHLI}/stats", params={"format": "ipl", "team": 999999}),
        422,
        "unknown_team",
    )
    by_team = ok(client.get("/api/v1/matches", params={"format": "ipl", "team": mi}))
    assert [m["id"] for m in by_team["items"]] == ["1216547"]


def test_ipl_comparison_scorecard_and_phase_splits(client: TestClient) -> None:
    rohit = person("1216547", "RG Sharma")
    body = ok(
        client.get(
            "/api/v1/compare",
            params={"player_a": KOHLI, "player_b": rohit, "format": "ipl", "season": 2020},
        )
    )
    assert body["filters"]["format"] == "ipl" and body["filters"]["season"] == 2020
    assert [s["sample"]["matches"] for s in body["players"]] == [1, 1]
    phase = ok(
        client.get(
            "/api/v1/compare",
            params={"player_a": KOHLI, "player_b": rohit, "format": "ipl", "phase": "death"},
        )
    )
    assert phase["filters"]["phase"] == "death"
    splits = ok(client.get(f"/api/v1/players/{KOHLI}/splits/phase", params={"format": "ipl"}))
    assert splits["available"] and {r["label"] for r in splits["rows"]} <= {
        "powerplay",
        "middle",
        "death",
    }
    tie = ok(client.get("/api/v1/matches/1216547"))
    assert tie["format"] == "ipl" and tie["season"] == "2020"
    assert tie["result"] == "Match tied (Royal Challengers Bangalore won the super over)"
    assert [c["is_super_over"] for c in tie["innings"]] == [False, False, True, True]
