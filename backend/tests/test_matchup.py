"""Batter v bowler (``GET /api/v1/matchups``) against real Cricsheet fixtures.

Expected values come from the source JSON, never from the engine: ``source_matchups`` re-counts
every batter/bowler pair directly from the fixture files with the rules written out below
(docs/statistics-definitions.md §3-§6), and the pinned examples were read from the raw
deliveries of the named matches.
"""

from collections import Counter, defaultdict
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event, pool, text

from app.core.config import BACKEND_DIR
from app.ingest.pipeline import Selection, run_import
from app.ingest.sources import MatchFormat
from app.main import create_app
from app.services.stats import StatsFilter, StatsService
from tests.conftest import make_settings
from tests.ingest_support import EXTRA_FIXTURE_IDS, FIXTURE_IDS, build_raw_dir, load_fixture

pytestmark = pytest.mark.db

ARCHIVE_FORMATS = {
    "tests_male_json": "test",
    "odis_male_json": "odi",
    "t20s_male_json": "t20i",
    "ipl_male_json": "ipl",
}
FIXTURES = [
    (mid, fmt)
    for ids in (FIXTURE_IDS, EXTRA_FIXTURE_IDS)
    for archive, fmt in ARCHIVE_FORMATS.items()
    for mid in ids[archive]
]
# Written out from the Laws (docs §3), independently of app.services.stats.rules.
CREDITED = {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}
NOT_OUT = {"retired hurt", "retired not out"}

KOHLI, BUMRAH, ABD = "ba607b88", "462411b3", "c4487b84"
RABADA = "e62dd25d"
IPL_SUPER_OVER_MATCH = "1216547"  # RCB v MI, 2020-09-28, tie decided by a super over
TEST_MATCH = "1387604"  # South Africa v India, Cape Town, 2024-01-03


def source_matchups() -> dict[tuple[str, str, str], Counter]:
    """(format, batter ID, bowler ID) -> counts straight from the fixture JSON."""
    result: dict[tuple[str, str, str], Counter] = defaultdict(Counter)
    for mid, fmt in FIXTURES:
        match = load_fixture(mid)
        reg = match["info"]["registry"]["people"]
        for inn in match["innings"]:
            for over in inn["overs"]:
                for d in over["deliveries"]:
                    c = result[(fmt, reg[d["batter"]], reg[d["bowler"]])]
                    if inn.get("super_over"):
                        c["super_over"] += 1
                        continue
                    extras, bat = d.get("extras", {}), d["runs"]["batter"]
                    boundary = not d["runs"].get("non_boundary", False)
                    c["matches:" + mid] = 1
                    c["deliveries"] += 1
                    c["runs"] += bat
                    c["balls_faced"] += "wides" not in extras
                    c["dots"] += "wides" not in extras and bat == 0
                    c["fours"] += bat == 4 and boundary
                    c["sixes"] += bat == 6 and boundary
                    c["legal_balls"] += "wides" not in extras and "noballs" not in extras
                    c["runs_conceded"] += bat + extras.get("wides", 0) + extras.get("noballs", 0)
                    c["bowler_dots"] += (
                        "wides" not in extras
                        and "noballs" not in extras
                        and bat + extras.get("wides", 0) + extras.get("noballs", 0) == 0
                    )
                    c["byes"] += extras.get("byes", 0)
                    c["legbyes"] += extras.get("legbyes", 0)
                    c["penalty_runs"] += extras.get("penalty", 0)
                    for w in d.get("wickets", []):
                        if w["player_out"] != d["batter"]:
                            continue
                        if w["kind"] in CREDITED:
                            c["credited"] += 1
                            c["kind:" + w["kind"]] += 1
                        elif w["kind"] not in NOT_OUT:
                            c["other:" + w["kind"]] += 1
    return result


SOURCE = source_matchups()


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
    assert stats.loaded["inserted"] == len(FIXTURES)
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def client(engine: Engine, test_database_url: str) -> Iterator[TestClient]:
    app = create_app(make_settings(database_url=test_database_url))
    with TestClient(app) as test_client:
        yield test_client


def get(client: TestClient, batter: str, bowler: str, **params):
    return client.get("/api/v1/matchups", params={"batter": batter, "bowler": bowler, **params})


def ok(response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


def error(response, status: int, code: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()["error"]
    assert body["code"] == code
    return body


def team_id(engine: Engine, name: str) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT id FROM teams WHERE name = :n"), {"n": name}).scalar_one()


# --- reconciliation against the source deliveries -------------------------------------------------


def test_every_fixture_pair_reconciles_with_the_source_deliveries(engine: Engine) -> None:
    """All batter/bowler pairs in every fixture match, in all four formats."""
    assert {fmt for fmt, _, _ in SOURCE} == set(ARCHIVE_FORMATS.values())
    checked = 0
    with engine.connect() as conn:
        service = StatsService(conn)
        for (fmt, batter, bowler), c in sorted(SOURCE.items()):
            m = service.matchup(batter, bowler, StatsFilter(format=MatchFormat(fmt.upper())))
            assert (
                m.runs,
                m.balls_faced,
                m.dots,
                m.fours,
                m.sixes,
                m.deliveries,
                m.legal_balls,
                m.runs_conceded,
                m.bowler_dots,
                m.byes,
                m.legbyes,
                m.penalty_runs,
                m.dismissals,
                m.super_over_deliveries_excluded,
            ) == (
                c["runs"],
                c["balls_faced"],
                c["dots"],
                c["fours"],
                c["sixes"],
                c["deliveries"],
                c["legal_balls"],
                c["runs_conceded"],
                c["bowler_dots"],
                c["byes"],
                c["legbyes"],
                c["penalty_runs"],
                c["credited"],
                c["super_over"],
            ), (fmt, batter, bowler)
            assert m.dismissal_kinds == {k[5:]: v for k, v in c.items() if k.startswith("kind:")}, (
                fmt,
                batter,
                bowler,
            )
            assert m.other_dismissals == {
                k[6:]: v for k, v in c.items() if k.startswith("other:")
            }, (fmt, batter, bowler)
            assert m.matches == sum(1 for k in c if k.startswith("matches:"))
            checked += 1
    assert checked == len(SOURCE) > 900  # every pair, not a sample


def test_pinned_test_example_kohli_v_rabada(client: TestClient) -> None:
    """1387604, read from the raw deliveries: 2nd innings 18 runs off 23 balls (24 deliveries,
    one wide that went for 5), caught off Rabada; 4th innings 7 off 6."""
    body = ok(get(client, KOHLI, RABADA, format="test"))
    assert body["batter"]["name"] == "V Kohli" and body["bowler"]["name"] == "K Rabada"
    assert body["batting"] | {"strike_rate": None, "dot_ball_percentage": None} == {
        "runs": 25,
        "balls_faced": 29,
        "fours": 2,
        "sixes": 1,
        "dots": 18,
        "average": 25.0,
        "strike_rate": None,
        "dot_ball_percentage": None,
    }
    assert body["batting"]["strike_rate"] == pytest.approx(100 * 25 / 29)
    bowling = body["bowling"]
    assert (bowling["deliveries"], bowling["legal_balls"], bowling["overs"]) == (30, 29, "4.5")
    assert (bowling["runs_conceded"], bowling["wides"], bowling["wickets"]) == (30, 1, 1)
    assert bowling["economy"] == pytest.approx(30 / 29 * 6)
    assert bowling["average"] == 30.0 and bowling["strike_rate"] == 29.0
    assert body["dismissals"] == {
        "credited_to_bowler": 1,
        "by_kind": {"caught": 1},
        "not_credited": {},
    }
    assert body["sample"] | {"first_match_date": None, "last_match_date": None} == {
        "matches": 1,
        "innings": 2,
        "balls_faced": 29,
        "deliveries": 30,
        "first_match_date": None,
        "last_match_date": None,
        "super_over_deliveries_excluded": 0,
    }
    (match,) = body["matches"]
    assert match["match_id"] == TEST_MATCH and match["format"] == "test"
    assert match["batting_team"]["name"] == "India"
    assert match["bowling_team"]["name"] == "South Africa"
    assert [i["innings_number"] for i in match["innings"]] == [2, 4]
    assert [i["batting"]["runs"] for i in match["innings"]] == [18, 7]
    assert [i["bowling"]["runs_conceded"] for i in match["innings"]] == [23, 7]
    assert [i["dismissals"]["by_kind"] for i in match["innings"]] == [{"caught": 1}, {}]
    # The compact summary kept for compatibility agrees with the new sections.
    assert body["stats"]["runs"] == 25 and body["stats"]["dismissals"] == 1
    assert body["stats"]["balls_faced"] == 29 and body["stats"]["innings"] == 2


def test_pinned_ipl_example_super_over_and_leg_byes(client: TestClient) -> None:
    """1216547, raw deliveries: de Villiers 27 off 8 from Bumrah (2 fours, 3 sixes, 1 leg-bye
    not charged); 4 more balls in the super over are excluded. Kohli 1 off 4, plus 2 super-over
    balls excluded."""
    abd = ok(get(client, ABD, BUMRAH, format="ipl"))
    assert (abd["batting"]["runs"], abd["batting"]["balls_faced"]) == (27, 8)
    assert (abd["batting"]["fours"], abd["batting"]["sixes"]) == (2, 3)
    assert abd["bowling"]["runs_conceded"] == 27
    assert abd["bowling"]["extras_not_charged"] == {"byes": 0, "legbyes": 1, "penalty_runs": 0}
    assert abd["bowling"]["average"] is None and abd["bowling"]["strike_rate"] is None
    assert abd["batting"]["average"] is None  # never dismissed by Bumrah: undefined, not 0
    assert abd["sample"]["super_over_deliveries_excluded"] == 4
    assert any("super-over" in n for n in abd["notes"])
    kohli = ok(get(client, KOHLI, BUMRAH, format="ipl"))
    assert (kohli["batting"]["runs"], kohli["batting"]["balls_faced"]) == (1, 4)
    assert kohli["sample"]["super_over_deliveries_excluded"] == 2
    assert [m["match_id"] for m in kohli["matches"]] == [IPL_SUPER_OVER_MATCH]
    assert kohli["matches"][0]["format"] == "ipl"
    assert kohli["matches"][0]["batting_team"]["name"] == "Royal Challengers Bangalore"


# --- format separation and IPL isolation ----------------------------------------------------------


def test_formats_are_kept_separate(client: TestClient) -> None:
    both = [
        (b, w)
        for (fmt, b, w) in SOURCE
        if fmt == "odi" and ("t20i", b, w) in SOURCE and SOURCE[("odi", b, w)]["deliveries"]
    ]
    assert both, "fixtures should contain a pair that met in both ODIs and T20Is"
    batter, bowler = both[0]
    for fmt in ("odi", "t20i"):
        body = ok(get(client, batter, bowler, format=fmt))
        assert body["sample"]["deliveries"] == SOURCE[(fmt, batter, bowler)]["deliveries"]
        assert {m["format"] for m in body["matches"]} == {fmt}
        assert body["filters"]["format"] == fmt and body["filters"]["combined"] is False


def test_ipl_never_leaks_into_international_matchups(client: TestClient) -> None:
    ipl_pairs = [(b, w) for (fmt, b, w), c in SOURCE.items() if fmt == "ipl" and c["deliveries"]]
    intl_people = {p for (fmt, b, w) in SOURCE if fmt != "ipl" for p in (b, w)}
    # Players who also appear in international fixtures are the ones that could leak.
    risky = [(b, w) for b, w in ipl_pairs if b in intl_people or w in intl_people]
    assert risky
    for batter, bowler in risky:
        for fmt in ("test", "odi", "t20i"):
            body = ok(get(client, batter, bowler, format=fmt))
            assert body["sample"]["deliveries"] == SOURCE[(fmt, batter, bowler)]["deliveries"]
            assert "ipl" not in {m["format"] for m in body["matches"]}
        ipl = ok(get(client, batter, bowler, format="ipl"))
        assert {m["format"] for m in ipl["matches"]} == {"ipl"}
    # No combined/all-formats option exists for batter v bowler.
    error(get(client, KOHLI, BUMRAH, format="all"), 422, "validation_error")
    error(get(client, KOHLI, BUMRAH, format="t20i", combined="true"), 422, "unknown_parameter")
    with client.app.state.engine.connect() as conn, pytest.raises(ValueError, match="single"):
        StatsService(conn).matchup(KOHLI, BUMRAH, StatsFilter(combine_formats=True))


# --- filters --------------------------------------------------------------------------------------


def test_season_date_and_innings_filters(client: TestClient) -> None:
    season = ok(get(client, ABD, BUMRAH, format="ipl", season=2020))
    assert season["batting"]["runs"] == 27 and season["filters"]["season"] == 2020
    assert season["filters"]["from"] == "2020-01-01" and season["filters"]["to"] == "2020-12-31"
    other = ok(get(client, ABD, BUMRAH, format="ipl", season=2023))
    assert other["sample"]["deliveries"] == 0 and other["matches"] == []
    error(get(client, ABD, BUMRAH, format="t20i", season=2020), 422, "season_requires_ipl")
    error(
        get(client, ABD, BUMRAH, format="ipl", season=2020, **{"from": "2020-01-01"}),
        422,
        "invalid_filter",
    )

    window = {"from": "2024-01-03", "to": "2024-01-03"}
    assert ok(get(client, KOHLI, RABADA, format="test", **window))["batting"]["runs"] == 25
    before = ok(get(client, KOHLI, RABADA, format="test", to="2024-01-02"))
    assert before["sample"]["matches"] == 0
    error(
        get(client, KOHLI, RABADA, format="test", **{"from": "2024-02-01", "to": "2024-01-01"}),
        422,
        "invalid_date_range",
    )
    fourth = ok(get(client, KOHLI, RABADA, format="test", innings=4))
    assert (fourth["batting"]["runs"], fourth["sample"]["innings"]) == (7, 1)
    assert fourth["dismissals"]["credited_to_bowler"] == 0 and fourth["filters"]["innings"] == 4


def test_opponent_venue_and_phase_filters(client: TestClient, engine: Engine) -> None:
    # Opponent = the batter's opponent, i.e. the bowler's team.
    south_africa, india = team_id(engine, "South Africa"), team_id(engine, "India")
    same = ok(get(client, KOHLI, RABADA, format="test", opponent=south_africa))
    assert same["batting"]["runs"] == 25 and same["filters"]["opponent"]["name"] == "South Africa"
    own_team = ok(get(client, KOHLI, RABADA, format="test", opponent=india))
    assert own_team["sample"]["deliveries"] == 0
    error(get(client, KOHLI, RABADA, format="test", opponent=999999), 422, "unknown_team")

    venue = ok(get(client, KOHLI, RABADA, format="test"))["matches"][0]["venue"]
    at_venue = ok(get(client, KOHLI, RABADA, format="test", venue=venue["id"]))
    assert at_venue["batting"]["runs"] == 25
    error(get(client, KOHLI, RABADA, format="test", venue=999999), 422, "unknown_venue")

    total = ok(get(client, ABD, BUMRAH, format="ipl"))
    phases = [
        ok(get(client, ABD, BUMRAH, format="ipl", phase=p))
        for p in ("powerplay", "middle", "death")
    ]
    for key in ("runs", "balls_faced", "fours", "sixes", "dots"):
        assert sum(p["batting"][key] for p in phases) == total["batting"][key]
    assert sum(p["bowling"]["runs_conceded"] for p in phases) == total["bowling"]["runs_conceded"]
    assert phases[2]["filters"]["phase"] == "death"
    error(get(client, KOHLI, RABADA, format="test", phase="death"), 422, "phase_not_available")


# --- validation and empty results -----------------------------------------------------------------


def test_validation_and_errors(client: TestClient) -> None:
    error(get(client, "XYZ", BUMRAH, format="ipl"), 422, "validation_error")
    error(get(client, KOHLI, "ba607b8", format="ipl"), 422, "validation_error")
    error(get(client, "00000000", BUMRAH, format="ipl"), 404, "player_not_found")
    error(get(client, KOHLI, "00000000", format="ipl"), 404, "player_not_found")
    error(get(client, KOHLI, KOHLI, format="ipl"), 422, "same_player")
    error(get(client, KOHLI, BUMRAH), 422, "format_required")
    error(get(client, KOHLI, BUMRAH, format="ipl", innings=5), 422, "validation_error")
    error(get(client, KOHLI, BUMRAH, format="ipl", phase="late"), 422, "validation_error")
    error(
        client.get(f"/api/v1/matchups?batter={KOHLI}&batter={ABD}&bowler={BUMRAH}&format=ipl"),
        422,
        "repeated_parameter",
    )


def test_players_who_never_met(client: TestClient) -> None:
    # Mathews was timed out in 1384429 without facing a ball from Shakib.
    mathews = load_fixture("1384429")["info"]["registry"]["people"]["AD Mathews"]
    shakib = load_fixture("1384429")["info"]["registry"]["people"]["Shakib Al Hasan"]
    body = ok(get(client, mathews, shakib, format="odi"))
    assert body["sample"] == {
        "matches": 0,
        "innings": 0,
        "balls_faced": 0,
        "deliveries": 0,
        "first_match_date": None,
        "last_match_date": None,
        "super_over_deliveries_excluded": 0,
    }
    assert body["matches"] == [] and body["bowling"]["overs"] == "0.0"
    for rate in ("strike_rate", "average", "dot_ball_percentage"):
        assert body["batting"][rate] is None
    for rate in ("economy", "average", "strike_rate", "dot_ball_percentage"):
        assert body["bowling"][rate] is None
    assert any("No deliveries" in n for n in body["notes"])


def test_matchup_uses_a_fixed_number_of_queries(client: TestClient, engine: Engine) -> None:
    statements: list[str] = []

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    app_engine = client.app.state.engine
    event.listen(app_engine, "before_cursor_execute", count)
    try:
        # The bound does not depend on how many matches or deliveries the pair shares (the
        # fielder lookup runs only when one of the deliveries has a wicket).
        for batter, bowler, fmt in ((KOHLI, RABADA, "test"), (ABD, BUMRAH, "ipl")):
            statements.clear()
            ok(get(client, batter, bowler, format=fmt))
            assert len(statements) <= 13
    finally:
        event.remove(app_engine, "before_cursor_execute", count)
    deliveries = [s for s in statements if "FROM deliveries" in s]
    assert all("batter_id" in s and "bowler_id" in s for s in deliveries)


# --- the existing Player v Player comparison is unchanged -----------------------------------------


def test_player_v_player_contract_is_unchanged(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    compare = spec["paths"]["/api/v1/compare"]["get"]
    assert sorted(p["name"] for p in compare["parameters"]) == sorted(
        [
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
        ]
    )
    side = spec["components"]["schemas"]["ComparisonSideOut"]["properties"]
    assert set(side) == {
        "player",
        "photo",
        "sample",
        "batting",
        "bowling",
        "fielding",
        "team_record",
    }
    response = spec["components"]["schemas"]["ComparisonResponse"]["properties"]
    assert set(response) == {"filters", "players", "notes", "coverage", "source"}
    error(
        client.get("/api/v1/compare", params={"batter": KOHLI, "bowler": BUMRAH, "format": "ipl"}),
        422,
        "unknown_parameter",
    )
