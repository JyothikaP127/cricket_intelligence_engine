"""Statistics engine against real imported Cricsheet fixtures in the PostgreSQL test database.

Expected values are taken from the source JSON (targets, margins, recorded wicket kinds), not
from the engine itself. The test database is migrated and loaded once for this module.
"""

import json
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, event, pool, select, text

from app.core.config import BACKEND_DIR
from app.ingest.pipeline import Selection, run_import
from app.ingest.sources import MatchFormat
from app.models import Match
from app.services.stats import MatchNotFound, PlayerNotFound, StatsFilter, StatsService
from app.services.stats.reconcile import INTERNAL_CHECKS, reconcile
from tests.ingest_support import EXTRA_FIXTURE_IDS, FIXTURE_IDS, build_raw_dir, load_fixture

pytestmark = pytest.mark.db

ALL_IDS = [m for ids in (*FIXTURE_IDS.values(), *EXTRA_FIXTURE_IDS.values()) for m in ids]


@pytest.fixture(scope="module")
def loaded(test_database_url: str, tmp_path_factory) -> Iterator[Engine]:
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
    raw = build_raw_dir(tmp_path_factory.mktemp("raw"), include_extra=True)
    _, stats = run_import(engine, raw, Selection(list(MatchFormat), None, None))
    assert stats.loaded["inserted"] == len(ALL_IDS)
    yield engine
    engine.dispose()


@pytest.fixture
def conn(loaded: Engine) -> Iterator[Connection]:
    with loaded.connect() as connection:
        yield connection


def match_id(conn: Connection, source_id: str) -> int:
    return conn.execute(select(Match.id).where(Match.source_match_id == source_id)).scalar_one()


def person(source_id: str, name: str) -> str:
    return load_fixture(source_id)["info"]["registry"]["people"][name]


def source_deliveries(source_id: str):
    for inn in load_fixture(source_id)["innings"]:
        for over in inn["overs"]:
            for d in over["deliveries"]:
                yield inn, over["over"], d


# --- reconciliation ------------------------------------------------------------------------------


def test_reconciliation_of_all_fixture_matches(conn: Connection) -> None:
    report = reconcile(conn)
    assert report.matches == len(ALL_IDS)
    for name in INTERNAL_CHECKS:
        assert report.checks[name].checked > 0
        assert report.checks[name].failed == 0, (name, report.checks[name].examples)
    assert report.ok
    # The two known source discrepancies (Phase 4 audit) are reported, not "fixed".
    found = {(d["check"], d["source_match_id"]) for d in report.source_discrepancies()}
    assert found == {("margin_runs", "1495657"), ("target", "1457218")}
    assert report.checks["target"].checked >= 10


def test_totals_match_source_targets_and_margins(conn: Connection) -> None:
    service = StatsService(conn)
    for source_id in ALL_IDS:
        info = load_fixture(source_id)["info"]
        cards = [
            c
            for c in service.scorecards([match_id(conn, source_id)]).popitem()[1]
            if not c.is_super_over
        ]
        raw_innings = [i for i in load_fixture(source_id)["innings"] if not i.get("super_over")]
        for card, raw in zip(cards, raw_innings, strict=True):
            raw_total = sum(d["runs"]["total"] for o in raw["overs"] for d in o["deliveries"])
            pen = raw.get("penalty_runs", {})
            assert card.total == raw_total + pen.get("pre", 0) + pen.get("post", 0)
        outcome = info["outcome"]
        if "wickets" in outcome.get("by", {}) and "method" not in outcome and len(cards) >= 2:
            # e.g. "won by 3 wickets" with 11 players: the chasing side lost 10 - 3 wickets.
            chasing = cards[-1]
            team_size = len(info["players"][outcome["winner"]])
            if team_size == 11:
                assert chasing.wickets == 10 - outcome["by"]["wickets"], source_id


def test_timed_out_batter_and_two_wicket_ball_from_2023_world_cup(conn: Connection) -> None:
    """1384429: Angelo Mathews was timed out; recorded on a ball that also took a catch."""
    service = StatsService(conn)
    cards = service.scorecards([match_id(conn, "1384429")]).popitem()[1]
    mathews = person("1384429", "AD Mathews")
    row = next(r for c in cards for r in c.batting if r.player_id == mathews)
    assert (row.dismissal_kind, row.not_out, row.balls_faced, row.bowler_id) == (
        "timed out",
        False,
        0,
        None,
    )
    # Bowler of that delivery is credited with the catch only, not the timed out.
    _, _, d = next(
        (i, o, d)
        for i, o, d in source_deliveries("1384429")
        if any(w["kind"] == "timed out" for w in d.get("wickets", []))
    )
    bowler = person("1384429", d["bowler"])
    credited = sum(
        1
        for _, _, x in source_deliveries("1384429")
        if x["bowler"] == d["bowler"]
        for w in x.get("wickets", [])
        if w["kind"] in {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}
    )
    figures = next(r for c in cards for r in c.bowling if r.player_id == bowler)
    assert figures.wickets == credited


def test_retired_out_and_stumping_on_the_same_ball(conn: Connection) -> None:
    """1534056: one delivery records 'retired out' (R Mazumder) and 'stumped' (AA Senn)."""
    cards = StatsService(conn).scorecards([match_id(conn, "1534056")]).popitem()[1]
    rows = {r.player_id: r for c in cards for r in c.batting}
    retired = rows[person("1534056", "R Mazumder")]
    stumped = rows[person("1534056", "AA Senn")]
    assert (retired.dismissal_kind, retired.not_out, retired.bowler_id) == (
        "retired out",
        False,
        None,
    )
    assert stumped.dismissal_kind == "stumped" and stumped.bowler_id is not None


def test_penalty_runs_before_innings_are_in_the_total(conn: Connection) -> None:
    """1486776: 10 penalty runs credited to the second innings before it started."""
    cards = StatsService(conn).scorecards([match_id(conn, "1486776")]).popitem()[1]
    first, second = cards[0], cards[1]
    raw = load_fixture("1486776")["innings"][1]
    assert raw["penalty_runs"] == {"pre": 10} and second.penalty_runs_pre == 10
    assert second.target_runs == first.total + 1 == raw["target"]["runs"]
    assert second.fall_of_wickets[0].score >= 10  # the penalty runs count from the first ball


def test_stumped_off_a_wide_is_credited_and_not_a_ball_faced(conn: Connection) -> None:
    inn, _, d = next(
        (i, o, d)
        for i, o, d in source_deliveries("1383068")
        if "wides" in d.get("extras", {})
        and any(w["kind"] == "stumped" for w in d.get("wickets", []))
    )
    service = StatsService(conn)
    batter = person("1383068", d["batter"])
    flt = StatsFilter(format=MatchFormat.T20I)
    line = next(
        b
        for b in service.batting_innings(batter, flt)
        if b.innings.match_id == match_id(conn, "1383068")
    )
    faced = sum(
        1
        for i, _, x in source_deliveries("1383068")
        if i["team"] == inn["team"]
        and x["batter"] == d["batter"]
        and "wides" not in x.get("extras", {})
    )
    assert line.dismissal_kind == "stumped" and line.dismissal_bowler_id == person(
        "1383068", d["bowler"]
    )
    assert line.balls_faced == faced


def test_shared_over_gives_no_maiden(conn: Connection) -> None:
    """1400988 has an over bowled by two bowlers; neither gets a maiden for it."""
    shared = {}
    for inn, over, d in source_deliveries("1400988"):
        shared.setdefault((inn["team"], over), set()).add(d["bowler"])
    (team, over), bowlers = next((k, v) for k, v in shared.items() if len(v) > 1)
    cards = StatsService(conn).scorecards([match_id(conn, "1400988")]).popitem()[1]
    card = next(
        c for c in cards if load_fixture("1400988")["innings"][c.innings_number - 1]["team"] == team
    )
    legal = {
        person("1400988", b): sum(
            1
            for i, o, d in source_deliveries("1400988")
            if i["team"] == team
            and d["bowler"] == b
            and not ({"wides", "noballs"} & set(d.get("extras", {})))
        )
        for b in bowlers
    }
    for row in card.bowling:
        if row.player_id in legal:
            assert row.legal_balls == legal[row.player_id]


# --- service -------------------------------------------------------------------------------------


def test_player_and_match_scopes_agree(conn: Connection) -> None:
    """Per-player queries (indexed player scope) and per-match scorecards produce the same
    batting and bowling lines for every player in these matches."""
    service = StatsService(conn)
    for source_id in ("1387604", "1384429", "1424761", "1187669"):
        mid = match_id(conn, source_id)
        fmt = MatchFormat(conn.execute(select(Match.format).where(Match.id == mid)).scalar_one())
        flt = StatsFilter(format=fmt)
        for card in service.scorecards([mid])[mid]:
            if card.is_super_over:
                continue
            for row in card.batting:
                line = next(
                    b
                    for b in service.batting_innings(row.player_id, flt)
                    if b.innings.innings_id == card.innings_id
                )
                assert (line.runs, line.balls_faced, line.fours, line.sixes, line.dismissed) == (
                    row.runs,
                    row.balls_faced,
                    row.fours,
                    row.sixes,
                    not row.not_out,
                )
            for row in card.bowling:
                line = next(
                    b
                    for b in service.bowling_innings(row.player_id, flt)
                    if b.innings.innings_id == card.innings_id
                )
                assert (line.legal_balls, line.runs_conceded, line.wickets, line.maidens) == (
                    row.legal_balls,
                    row.runs_conceded,
                    row.wickets,
                    row.maidens,
                )


def test_formats_are_kept_separate(conn: Connection) -> None:
    service = StatsService(conn)
    player = person("1387604", "V Kohli")
    by_format = service.player_stats_by_format(player)
    assert by_format["TEST"].matches == 1 and by_format["TEST"].batting.innings == 2
    assert by_format["ODI"].matches == 0 and by_format["ODI"].batting.innings == 0
    assert by_format["ODI"].batting.average is None and by_format["ODI"].bowling.economy is None
    combined = service.player_stats(player, StatsFilter(combine_formats=True))
    assert combined.filter["combined"] is True
    assert combined.batting.runs == sum(s.batting.runs for s in by_format.values())


def test_player_not_found_and_match_not_found(conn: Connection) -> None:
    service = StatsService(conn)
    with pytest.raises(PlayerNotFound):
        service.player_stats("00000000", StatsFilter(format=MatchFormat.ODI))
    with pytest.raises(MatchNotFound):
        service.match_summary(10**12)


def test_splits_head_to_head_recent_form_and_matchup(conn: Connection) -> None:
    service = StatsService(conn)
    mid = match_id(conn, "1384429")
    shakib = person("1384429", "Shakib Al Hasan")
    flt = StatsFilter(format=MatchFormat.ODI)

    phases = service.splits(shakib, flt, "phase")
    assert phases.available and [r.key for r in phases.rows] == ["powerplay", "middle", "death"]
    total = service.player_stats(shakib, flt)
    assert sum(r.bowling.legal_balls for r in phases.rows) == total.bowling.legal_balls
    assert sum(r.batting.runs for r in phases.rows) == total.batting.runs
    test_phase = service.splits(
        person("1387604", "V Kohli"), StatsFilter(format=MatchFormat.TEST), "phase"
    )
    assert not test_phase.available and test_phase.rows == []

    sri_lanka = conn.execute(text("SELECT id FROM teams WHERE name = 'Sri Lanka'")).scalar_one()
    h2h = service.head_to_head(shakib, sri_lanka, flt)
    assert h2h.matches == 1 and h2h.team_record.won == 1  # Bangladesh won by 3 wickets
    assert h2h.bowling.wickets == total.bowling.wickets  # his only ODI fixture is v Sri Lanka

    form = service.recent_form(shakib, MatchFormat.ODI, limit=5)
    assert [p.match_id for p in form] == [mid] and form[0].team_result == "won"

    mathews = person("1384429", "AD Mathews")
    m = service.matchup(mathews, shakib, flt)
    raw = [
        d
        for _, _, d in source_deliveries("1384429")
        if d["batter"] == "AD Mathews" and d["bowler"] == "Shakib Al Hasan"
    ]
    assert m.balls_faced == sum(1 for d in raw if "wides" not in d.get("extras", {}))
    assert m.runs == sum(d["runs"]["batter"] for d in raw)

    summary = service.match_summary(mid)
    assert summary.source_match_id == "1384429" and len(summary.innings) == 2
    assert summary.names[mathews] and summary.outcome_by_wickets == 3


def test_player_stats_uses_a_fixed_number_of_queries(loaded: Engine) -> None:
    statements: list[str] = []

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(loaded, "before_cursor_execute", count)
    try:
        with loaded.connect() as conn:
            service = StatsService(conn)
            for name, source_id, fmt in (
                ("V Kohli", "1387604", MatchFormat.TEST),
                ("Shakib Al Hasan", "1384429", MatchFormat.ODI),
            ):
                statements.clear()
                service.player_stats(person(source_id, name), StatsFilter(format=fmt))
                assert len(statements) <= 7, statements  # person, appearances, 4 for deliveries
            all_matches = list(conn.execute(select(Match.id)).scalars())
            statements.clear()
            service.scorecards(all_matches)
            few = len(statements)
            statements.clear()
            service.scorecards(all_matches[:2])
            assert len(statements) == few <= 7  # independent of the number of matches
    finally:
        event.remove(loaded, "before_cursor_execute", count)


def test_fixture_extra_matches_parse_and_validate_without_errors() -> None:
    from app.ingest.parse import parse_match
    from app.ingest.validate import validate_match

    for ids in EXTRA_FIXTURE_IDS.values():
        for source_id in ids:
            raw = json.dumps(load_fixture(source_id)).encode()
            assert not validate_match(parse_match(raw, f"{source_id}.json", "x")).has_errors
