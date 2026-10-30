"""Unit tests for the statistics engine on explicitly constructed delivery scenarios."""

from datetime import date

import pytest

from app.ingest.sources import MatchFormat
from app.services.stats.aggregate import (
    matchup,
    phase_splits,
    recent_form,
    split_batting,
    split_bowling,
    team_record,
    team_result,
    within,
)
from app.services.stats.batting import batting_innings, summarise_batting
from app.services.stats.bowling import bowling_innings, maiden_bowler, summarise_bowling
from app.services.stats.fielding import fielding_record
from app.services.stats.models import Appearance, BattingInnings, BowlingInnings
from app.services.stats.repository import StatsFilter
from app.services.stats.rules import (
    format_overs,
    is_credited_to_bowler,
    is_dismissal,
    phase_for,
    ratio,
)
from app.services.stats.scorecard import innings_scorecard
from tests.stats_builders import Over, innings, out


def bat(balls, player="A"):
    lines = batting_innings(balls, {player})
    assert len(lines) <= 1
    return lines[0] if lines else None


def bowl(balls, player="X"):
    lines = bowling_innings(balls, {player})
    assert len(lines) <= 1
    return lines[0] if lines else None


# --- rules ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "out_", "credited"),
    [
        ("bowled", True, True),
        ("caught", True, True),
        ("caught and bowled", True, True),
        ("lbw", True, True),
        ("stumped", True, True),
        ("hit wicket", True, True),
        ("run out", True, False),
        ("retired out", True, False),
        ("timed out", True, False),
        ("obstructing the field", True, False),
        ("handled the ball", True, False),
        ("hit the ball twice", True, False),
        ("retired hurt", False, False),
        ("retired not out", False, False),
    ],
)
def test_dismissal_rules(kind: str, out_: bool, credited: bool) -> None:
    assert is_dismissal(kind) is out_
    assert is_credited_to_bowler(kind) is credited


def test_ratio_and_overs_notation() -> None:
    assert ratio(10, 0) is None and ratio(0, 5) == 0
    assert ratio(45, 30, 100) == 150
    assert format_overs(27) == "4.3" and format_overs(0) == "0.0" and format_overs(120) == "20.0"


@pytest.mark.parametrize(
    ("fmt", "over_number", "phase"),
    [
        ("T20I", 0, "powerplay"),
        ("T20I", 5, "powerplay"),
        ("T20I", 6, "middle"),
        ("T20I", 14, "middle"),
        ("T20I", 15, "death"),
        ("T20I", 19, "death"),
        ("T20I", 20, None),
        ("ODI", 9, "powerplay"),
        ("ODI", 10, "middle"),
        ("ODI", 39, "middle"),
        ("ODI", 40, "death"),
        ("ODI", 49, "death"),
        ("ODI", 50, None),
        ("TEST", 0, None),
        ("TEST", 80, None),
    ],
)
def test_phase_boundaries(fmt: str, over_number: int, phase: str | None) -> None:
    assert phase_for(fmt, over_number) == phase


# --- batting -------------------------------------------------------------------------------------


def test_normal_batting_innings() -> None:
    o = Over(innings())
    for runs in (1, 4, 0, 6, 2):
        o.ball(0, runs)
    line = bat(o.balls)
    assert (line.runs, line.balls_faced, line.fours, line.sixes, line.dots) == (13, 5, 1, 1, 1)
    assert line.not_out and line.dismissal_kind is None


def test_extras_and_balls_faced() -> None:
    o = Over(innings())
    o.ball(0, wides=1)  # wide: not a ball faced, no batter runs
    o.ball(0, wides=5)  # wide that went for four: 5 wides, still not faced
    o.ball(0, 4, noballs=1)  # no-ball hit for four: faced, four to the batter
    o.ball(0, noballs=1, byes=2)  # byes off a no-ball: faced, 0 batter runs
    o.ball(0, legbyes=1)
    o.ball(0, byes=4)
    o.ball(0, penalty=5)
    line = bat(o.balls)
    assert (line.runs, line.balls_faced, line.fours) == (4, 5, 1)
    assert line.dots == 4


def test_non_boundary_four_is_not_a_four() -> None:
    o = Over(innings())
    o.ball(0, 4, non_boundary=True)
    o.ball(0, 6)
    line = bat(o.balls)
    assert (line.runs, line.fours, line.sixes) == (10, 0, 1)


def test_non_striker_only_innings_and_run_out_at_non_strikers_end() -> None:
    o = Over(innings())
    o.ball(0, 1, batter="B", non_striker="A")
    o.ball(0, 0, batter="B", non_striker="A", wickets=(out("run out", "A", "F1", "F2"),))
    line = bat(o.balls)
    assert (line.balls_faced, line.runs) == (0, 0)
    assert line.dismissed and line.dismissal_kind == "run out"
    assert line.dismissal_bowler_id is None  # run outs are not credited to the bowler
    assert line.dismissal_fielder_ids == ("F1", "F2")


def test_retired_hurt_then_returns_and_is_dismissed() -> None:
    o = Over(innings())
    o.ball(0, 2)
    o.ball(0, wickets=(out("retired hurt", "A"),))
    retired = bat(list(o.balls))
    assert retired.not_out and retired.dismissal_kind == "retired hurt"
    o.ball(5, 1, batter="A")
    o.ball(5, wickets=(out("caught", "A", "F"),))
    returned = bat(o.balls)
    assert returned.dismissed and returned.dismissal_kind == "caught"
    assert returned.dismissal_bowler_id == "X" and returned.runs == 3


@pytest.mark.parametrize(("kind", "dismissed"), [("retired not out", False), ("retired out", True)])
def test_retirements(kind: str, dismissed: bool) -> None:
    o = Over(innings())
    o.ball(0, 3)
    o.ball(0, wickets=(out(kind, "A"),))
    line = bat(o.balls)
    assert line.dismissed is dismissed and line.dismissal_bowler_id is None
    assert bowl(o.balls).wickets == 0


def test_timed_out_counts_as_an_innings_without_a_ball() -> None:
    o = Over(innings())
    o.ball(0, 1, batter="B", non_striker="C", wickets=(out("timed out", "A"),))
    line = bat(o.balls)
    assert line is not None and line.dismissed and line.balls_faced == 0
    assert bowl(o.balls).wickets == 0
    assert summarise_batting([line]).average == 0.0  # 0 runs / 1 dismissal


def test_two_wickets_on_one_delivery() -> None:
    o = Over(innings())
    o.ball(0, 0, wickets=(out("caught", "A", "F"), out("retired hurt", "B")))
    lines = {line.player_id: line for line in batting_innings(o.balls)}
    assert lines["A"].dismissed and not lines["B"].dismissed
    assert bowl(o.balls).wickets == 1


def test_super_overs_are_excluded_by_default() -> None:
    regular, super_over = Over(innings(1)), Over(innings(2, number=3, is_super_over=True))
    regular.ball(0, 4)
    super_over.ball(0, 6)
    balls = regular.balls + super_over.balls
    assert bat(balls).runs == 4
    assert batting_innings(balls, {"A"}, include_super_overs=True)[1].runs == 6
    assert bowl(balls).runs_conceded == 4


def test_batting_summary_rates_milestones_and_unavailable_values() -> None:
    def line(runs, balls, dismissed, i):
        return BattingInnings(innings(i), "A", runs=runs, balls_faced=balls, dismissed=dismissed)

    lines = [
        line(49, 40, True, 1),
        line(50, 30, True, 2),
        line(99, 80, False, 3),
        line(100, 90, True, 4),
        line(0, 1, True, 5),
        line(100, 70, False, 6),
    ]
    s = summarise_batting(lines)
    assert (s.innings, s.dismissals, s.not_outs, s.runs) == (6, 4, 2, 398)
    assert (s.fifties, s.hundreds, s.ducks) == (2, 2, 1)
    assert (s.highest_score, s.highest_score_not_out) == (100, True)  # tie: not out ranks higher
    assert s.average == pytest.approx(398 / 4)
    assert s.strike_rate == pytest.approx(100 * 398 / 311)

    unbeaten = summarise_batting([line(12, 10, False, 1)])
    assert unbeaten.average is None and unbeaten.strike_rate == 120.0
    empty = summarise_batting([])
    assert empty.innings == 0 and empty.average is None and empty.strike_rate is None
    assert empty.highest_score is None
    no_balls = summarise_batting([line(0, 0, False, 1)])
    assert no_balls.strike_rate is None and no_balls.dot_ball_percentage is None


# --- bowling -------------------------------------------------------------------------------------


def test_bowler_charges_and_legal_balls() -> None:
    o = Over(innings())
    o.ball(0, 1)
    o.ball(0, wides=1)
    o.ball(0, wides=5)
    o.ball(0, 4, noballs=1)
    o.ball(0, noballs=1, legbyes=1)
    o.ball(0, byes=4)
    o.ball(0, legbyes=2)
    o.ball(0, penalty=5)
    o.ball(0, 6)
    line = bowl(o.balls)
    # 1 + 1 + 5 + (4+1) + 1 + 6 = 19; byes, leg-byes and penalties are not charged.
    assert line.runs_conceded == 19
    assert (line.legal_balls, line.deliveries, line.wides, line.noballs) == (5, 9, 2, 2)
    s = summarise_bowling([line])
    assert s.overs == "0.5" and s.economy == pytest.approx(19 / 5 * 6)
    assert s.average is None and s.strike_rate is None  # no wickets


def test_wicket_credit_including_stumped_off_a_wide() -> None:
    o = Over(innings())
    kinds = [
        "bowled",
        "caught",
        "lbw",
        "hit wicket",
        "caught and bowled",
        "run out",
        "retired out",
        "obstructing the field",
        "handled the ball",
        "timed out",
    ]
    for i, kind in enumerate(kinds):
        o.ball(0, batter=f"P{i}", wickets=(out(kind, f"P{i}"),))
    o.ball(0, wides=1, batter="S", wickets=(out("stumped", "S", "K"),))
    line = bowl(o.balls)
    assert line.wickets == 6  # bowled, caught, lbw, hit wicket, c&b, stumped (off a wide)
    assert bat(o.balls, "S").balls_faced == 0  # a wide is not a ball faced


def test_maidens() -> None:
    info = innings(miscounted_overs=frozenset({3}))
    o = Over(info)
    o.six_dots(0)  # maiden
    for runs in (0, 0, 0, 0, 0):
        o.ball(1, runs)
    o.ball(1, byes=4)  # byes do not spoil a maiden
    for _ in range(6):
        o.ball(2)
    o.ball(2, wides=1)  # a wide spoils it
    for _ in range(5):
        o.ball(3)  # 5-ball over the umpire called (source marks it miscounted): complete
    for _ in range(5):
        o.ball(4)  # 5 legal balls, not marked: incomplete (e.g. innings ended)
    line = bowl(o.balls)
    assert line.maidens == 3


def test_shared_over_is_not_a_maiden_for_either_bowler() -> None:
    o = Over(innings())
    for _ in range(3):
        o.ball(0, bowler="X")
    for _ in range(3):
        o.ball(0, bowler="Y")  # X injured mid-over
    assert maiden_bowler(o.balls, o.info) is None
    lines = {line.player_id: line for line in bowling_innings(o.balls)}
    assert lines["X"].maidens == 0 and lines["Y"].maidens == 0
    assert lines["X"].legal_balls == 3 and lines["Y"].legal_balls == 3


def test_seven_ball_over_counts_as_complete() -> None:
    o = Over(innings())
    for _ in range(7):
        o.ball(0)
    assert bowl(o.balls).maidens == 1


def test_bowling_summary_best_figures_and_hauls() -> None:
    def line(i, match, w, r, balls=24):
        return BowlingInnings(
            innings(i, match_id=match), "X", legal_balls=balls, runs_conceded=r, wickets=w
        )

    s = summarise_bowling(
        [
            line(1, 1, 4, 30),
            line(2, 1, 1, 20),
            line(3, 2, 5, 40),
            line(4, 3, 5, 25),
            line(5, 4, 0, 10),
        ]
    )
    assert (s.best_innings_wickets, s.best_innings_runs) == (5, 25)
    assert (s.best_match_wickets, s.best_match_runs) == (5, 25)  # 4+1=5 for 50 is worse
    assert (s.four_wicket_innings, s.five_wicket_innings) == (1, 2)
    assert s.wickets == 15 and s.average == pytest.approx(125 / 15)
    assert s.strike_rate == pytest.approx(120 / 15) and s.overs == "20.0"
    only_wides = BowlingInnings(innings(), "X", deliveries=2, runs_conceded=2, wides=2)
    assert summarise_bowling([only_wides]).economy is None  # no legal balls


# --- fielding ------------------------------------------------------------------------------------


def test_fielding_credits() -> None:
    o = Over(innings())
    o.ball(0, wickets=(out("caught", "P1", "F"),))
    o.ball(0, bowler="F", batter="P2", wickets=(out("caught and bowled", "P2"),))
    o.ball(0, wides=1, batter="P3", wickets=(out("stumped", "P3", "F"),))
    o.ball(0, batter="P4", wickets=(out("run out", "P4", "G", "F"),))
    o.ball(0, batter="P5", wickets=(out("caught", "P5", "F", substitute=True),))
    o.ball(0, batter="P6", wickets=(out("caught", "P6", None, substitute=True),))
    record = fielding_record(o.balls, "F")
    assert (record.catches, record.caught_and_bowled, record.stumpings) == (2, 1, 1)
    assert record.run_out_involvements == 1 and record.catches_as_substitute == 1
    assert fielding_record(o.balls, "G").run_out_involvements == 1


# --- scorecard -----------------------------------------------------------------------------------


def test_scorecard_totals_fall_of_wickets_and_did_not_bat() -> None:
    info = innings(penalty_runs_pre=5, penalty_runs_post=5)
    o = Over(info)
    o.ball(0, 4)
    o.ball(0, wides=1)
    o.ball(0, 1)
    o.ball(0, batter="B", non_striker="A", wickets=(out("bowled", "B"),))
    o.ball(0, 2, batter="C", non_striker="A")
    o.ball(0, legbyes=1, batter="C", non_striker="A")
    o.ball(0, 0, batter="A", non_striker="C", wickets=(out("retired hurt", "A"),))
    o.ball(1, 6, batter="C", non_striker="D", bowler="Y")
    o.ball(1, 0, batter="C", non_striker="D", bowler="Y", wickets=(out("caught", "C", "F"),))
    card = innings_scorecard(info, o.balls, squad=["A", "B", "C", "D", "E"])
    assert card.total == 5 + 4 + 1 + 1 + 2 + 1 + 6 + 5
    assert card.wickets == 2  # retired hurt is not a wicket
    assert (card.legal_balls, card.overs) == (8, "1.2")
    assert (card.extras.wides, card.extras.legbyes, card.extras_total) == (1, 1, 2)
    assert [r.player_id for r in card.batting] == ["A", "B", "C", "D"]
    assert card.did_not_bat == ["E"]
    a = card.batting[0]
    assert a.not_out and a.dismissal_kind == "retired hurt" and a.runs == 5
    assert [(f.wicket_number, f.player_out_id, f.score, f.over) for f in card.fall_of_wickets] == [
        (1, "B", 5 + 4 + 1 + 1, "0.3"),  # 5 pre-innings penalty runs + 4 + wide + 1
        (2, "C", 5 + 4 + 1 + 1 + 2 + 1 + 6, "1.2"),
    ]
    # Reconciliation identities.
    pens = 10
    assert sum(r.runs for r in card.batting) + card.extras_total + pens == card.total
    bowler_runs = sum(r.runs_conceded for r in card.bowling)
    assert bowler_runs + card.extras.byes + card.extras.legbyes + pens == card.total
    assert card.run_rate == pytest.approx(card.total / 8 * 6)


def test_scorecard_of_innings_without_deliveries() -> None:
    card = innings_scorecard(innings(forfeited=True), [], squad=None)
    assert (card.total, card.wickets, card.overs, card.run_rate) == (0, 0, "0.0", None)
    assert card.batting == [] and card.did_not_bat == [] and card.forfeited


# --- phases, splits, form, head-to-head ----------------------------------------------------------


def test_phase_splits_t20i() -> None:
    o = Over(innings(fmt="T20I"))
    o.ball(0, 4)  # powerplay
    o.ball(5, 1)  # powerplay (over 6)
    o.ball(6, 6)  # middle (over 7)
    o.ball(15, 0, wickets=(out("caught", "A", "F"),))  # death (over 16)
    o.ball(16, 2, batter="B", non_striker="A")  # A only non-striker here (not counted)
    phases = phase_splits(o.balls, "A")
    assert list(phases) == ["powerplay", "middle", "death"]
    assert phases["powerplay"][0].runs == 5 and phases["powerplay"][0].dismissals == 0
    assert phases["middle"][0].runs == 6
    assert phases["death"][0].innings == 1 and phases["death"][0].dismissals == 1


def test_phase_splits_odi_and_test() -> None:
    o = Over(innings(fmt="ODI"))
    o.ball(9, 1)
    o.ball(10, 2)
    o.ball(40, 3)
    phases = phase_splits(o.balls, "A")
    assert [phases[p][0].runs for p in ("powerplay", "middle", "death")] == [1, 2, 3]
    t = Over(innings(fmt="TEST"))
    t.ball(0, 4)
    assert all(b.innings == 0 for b, _ in phase_splits(t.balls, "A").values())


def test_splits_by_opponent_venue_innings_and_year() -> None:
    games = [
        (innings(1, 1, day=date(2023, 5, 1), bowling_team=2, venue=10, number=1), 10),
        (innings(2, 2, day=date(2024, 5, 1), bowling_team=3, venue=10, number=2), 20),
        (innings(3, 3, day=date(2024, 6, 1), bowling_team=2, venue=11, number=1), 30),
    ]
    balls = []
    for info, runs in games:
        o = Over(info)
        o.ball(0, runs)
        balls += o.balls
    lines = batting_innings(balls, {"A"})
    assert {k: v.runs for k, v in split_batting(lines, "opponent").items()} == {2: 40, 3: 20}
    assert {k: v.runs for k, v in split_batting(lines, "venue").items()} == {10: 30, 11: 30}
    assert {k: v.runs for k, v in split_batting(lines, "innings_number").items()} == {1: 40, 2: 20}
    assert {k: v.runs for k, v in split_batting(lines, "year").items()} == {2023: 10, 2024: 50}
    bowl_lines = bowling_innings(balls, {"X"})
    # When bowling, the opponent is the batting team.
    assert set(split_bowling(bowl_lines, "opponent")) == {1}


def appearance(match_id, day, winner, result=None, team=1, opponent=2, eliminator=None):
    return Appearance(match_id, "T20I", day, team, opponent, 10, winner, result, eliminator)


def test_team_results_are_separate_from_individual_stats() -> None:
    apps = [
        appearance(1, date(2024, 1, 1), 1),
        appearance(2, date(2024, 1, 2), 2),
        appearance(3, date(2024, 1, 3), None, "tie", eliminator=1),
        appearance(4, date(2024, 1, 4), None, "no result"),
        appearance(5, date(2024, 1, 5), None, "draw"),
    ]
    assert [team_result(a) for a in apps] == ["won", "lost", "tied", "no result", "drawn"]
    r = team_record(apps)
    assert (r.matches, r.won, r.lost, r.tied, r.no_result, r.drawn, r.super_over_wins) == (
        5,
        1,
        1,
        1,
        1,
        1,
        1,
    )


def test_recent_form_is_chronological_and_distinguishes_did_not_bat() -> None:
    apps = [appearance(m, date(2024, 1, m), 1) for m in (3, 1, 4, 2)]
    balls = []
    for m in (1, 2, 4):  # did not bat in match 3
        o = Over(innings(m, m, day=date(2024, 1, m)))
        o.ball(0, m * 10)
        balls += o.balls
    form = recent_form(apps, batting_innings(balls, {"A"}), [], limit=3)
    assert [p.match_id for p in form] == [2, 3, 4]  # last three, oldest first
    assert [len(p.batting) for p in form] == [1, 0, 1]
    assert form[0].batting[0].runs == 20 and form[0].team_result == "won"
    assert recent_form(apps, [], [], limit=0) == []


def test_batter_v_bowler_matchup() -> None:
    o = Over(innings())
    o.ball(0, 4, bowler="X")
    o.ball(0, wides=1, bowler="X")
    o.ball(0, 0, bowler="X", wickets=(out("run out", "A", "F"),))  # not credited to X
    o.ball(1, 6, bowler="Y")
    o.ball(2, 0, bowler="X", wickets=(out("lbw", "A"),))
    m = matchup(o.balls, "A", "X")
    assert (m.runs, m.balls_faced, m.dismissals, m.fours, m.dots, m.innings) == (4, 3, 1, 1, 2, 1)
    assert m.average == 4.0 and m.strike_rate == pytest.approx(400 / 3)
    none = matchup(o.balls, "B", "X")
    assert none.balls_faced == 0 and none.average is None and none.strike_rate is None


def test_matchup_extras_batter_runs_v_bowler_runs() -> None:
    """Wides, no-balls, byes, leg-byes and penalty runs on deliveries from X to A."""
    o = Over(innings())
    o.ball(0, 4)  # 1 four
    o.ball(0, wides=1)  # 2 wide
    o.ball(0, wides=5)  # 3 wide that went for four more
    o.ball(0, 1, noballs=1)  # 4 no-ball, 1 off the bat
    o.ball(0, noballs=1, byes=2)  # 5 no-ball, 2 byes
    o.ball(0, byes=1)  # 6 bye
    o.ball(0, legbyes=4)  # 7 four leg-byes (not a four for the batter)
    o.ball(1, penalty=5)  # 8 penalty runs on a dot
    o.ball(1, 4, non_boundary=True)  # 9 four all run (not a boundary)
    o.ball(1)  # 10 dot
    o.ball(1, 6, bowler="Y")  # another bowler: excluded
    o.ball(1, 2, batter="B", non_striker="A")  # B on strike: excluded

    m = matchup(o.balls, "A", "X")
    # Batter: off the bat only; balls faced exclude the two wides.
    assert (m.runs, m.balls_faced, m.fours, m.sixes) == (9, 8, 1, 0)
    assert m.dots == 5  # balls 5, 6, 7, 8, 10
    assert m.strike_rate == pytest.approx(100 * 9 / 8)
    assert m.dot_ball_percentage == pytest.approx(100 * 5 / 8)
    # Bowler: 10 deliveries, 6 legal; charged 9 off the bat + 6 wides + 2 no-balls.
    assert (m.deliveries, m.legal_balls, m.overs) == (10, 6, "1.0")
    assert (m.runs_conceded, m.wides, m.noballs) == (17, 2, 2)
    assert m.bowler_dots == 4  # balls 6, 7, 8, 10 (byes/leg-byes/penalties are not charged)
    assert (m.byes, m.legbyes, m.penalty_runs) == (3, 4, 5)
    assert m.economy == pytest.approx(17.0)
    assert m.bowler_dot_ball_percentage == pytest.approx(100 * 4 / 6)
    # No dismissals: averages and the bowling strike rate are undefined, not zero.
    assert m.dismissals == 0 and m.average is None
    assert m.bowling_average is None and m.bowling_strike_rate is None
    # Identity: bowler runs + uncharged extras = every run scored on these deliveries.
    own = [b for b in o.balls if b.batter_id == "A" and b.bowler_id == "X"]
    assert m.runs_conceded + m.byes + m.legbyes + m.penalty_runs == sum(b.runs_total for b in own)


def test_matchup_dismissals_credited_and_not_credited() -> None:
    m1_inn1 = Over(innings(1, 1, fmt="TEST", day=date(2024, 1, 1), number=1))
    m1_inn1.ball(0, 2)
    m1_inn1.ball(0, wides=1, wickets=(out("stumped", "A", "K"),))  # credited, off a wide
    m1_inn3 = Over(innings(3, 1, fmt="TEST", day=date(2024, 1, 1), number=3))
    m1_inn3.ball(0, wickets=(out("run out", "B", "F"),))  # non-striker run out: not A's
    m1_inn3.ball(0, wickets=(out("run out", "A", "F"),))  # A out, not credited to X
    m2_inn1 = Over(innings(4, 2, fmt="TEST", day=date(2024, 2, 1), number=1))
    m2_inn1.ball(0, wickets=(out("retired hurt", "A"),))  # not a dismissal at all
    m2_inn1.ball(0, wickets=(out("caught", "A", "F"),))
    m2_inn2 = Over(innings(5, 2, fmt="TEST", day=date(2024, 2, 1), number=2))
    m2_inn2.ball(0, bowler="Y", wickets=(out("bowled", "A"),))  # another bowler's wicket
    m2_inn2.ball(1, wickets=(out("hit wicket", "A"),))
    sup = Over(innings(6, 2, fmt="TEST", day=date(2024, 2, 1), number=3, is_super_over=True))
    sup.ball(0, 6)
    sup.ball(0, wickets=(out("bowled", "A"),))
    balls = [*m1_inn1.balls, *m1_inn3.balls, *m2_inn1.balls, *m2_inn2.balls, *sup.balls]

    m = matchup(balls, "A", "X")
    assert m.dismissals == 3
    assert m.dismissal_kinds == {"stumped": 1, "caught": 1, "hit wicket": 1}
    assert m.other_dismissals == {"run out": 1}
    assert (m.deliveries, m.balls_faced, m.legal_balls, m.runs, m.runs_conceded) == (7, 6, 6, 2, 3)
    assert m.average == pytest.approx(2 / 3)
    assert m.bowling_average == pytest.approx(1.0) and m.bowling_strike_rate == pytest.approx(2.0)
    # Super-over deliveries (a six and a bowled) are never counted.
    assert m.super_over_deliveries_excluded == 2
    assert (m.matches, m.innings) == (2, 4)
    assert (m.first_match_date, m.last_match_date) == (date(2024, 1, 1), date(2024, 2, 1))

    first, second = m.by_match
    assert [line.innings.innings_number for line in first.innings] == [1, 3]
    assert (first.runs, first.deliveries, first.dismissals) == (2, 4, 1)
    assert first.other_dismissals == {"run out": 1} and first.dismissal_kinds == {"stumped": 1}
    assert first.innings[0].dismissal_kinds == {"stumped": 1}
    assert first.innings[1].other_dismissals == {"run out": 1}
    assert first.innings[1].dismissals == 0 and first.innings[1].bowling_average is None
    assert (first.batting_team_id, first.bowling_team_id, first.format) == (1, 2, "TEST")
    assert [line.innings.innings_number for line in second.innings] == [1, 2]
    assert second.dismissal_kinds == {"caught": 1, "hit wicket": 1}
    # Totals equal the sum of the per-match lines, which equal the sum of their innings.
    assert sum(x.deliveries for x in m.by_match) == m.deliveries
    assert all(x.deliveries == sum(i.deliveries for i in x.innings) for x in m.by_match)


def test_matchup_phase_and_empty() -> None:
    o = Over(innings(fmt="T20I"))
    o.ball(0, 4)  # powerplay
    o.ball(10, 1)  # middle
    o.ball(18, 6)  # death
    total = matchup(o.balls, "A", "X")
    by_phase = {p: matchup(o.balls, "A", "X", p) for p in ("powerplay", "middle", "death")}
    assert [by_phase[p].runs for p in ("powerplay", "middle", "death")] == [4, 1, 6]
    assert by_phase["death"].sixes == 1 and by_phase["death"].fours == 0
    assert sum(x.balls_faced for x in by_phase.values()) == total.balls_faced == 3

    empty = matchup([], "A", "X")
    assert (empty.deliveries, empty.matches, empty.innings, empty.by_match) == (0, 0, 0, [])
    assert empty.first_match_date is None and empty.overs == "0.0"
    for rate in (
        empty.average,
        empty.strike_rate,
        empty.dot_ball_percentage,
        empty.economy,
        empty.bowling_average,
        empty.bowling_strike_rate,
        empty.bowler_dot_ball_percentage,
    ):
        assert rate is None


def test_date_window_and_filter_validation() -> None:
    assert within(date(2024, 1, 1), date(2024, 1, 1), date(2024, 1, 1))
    assert not within(date(2023, 12, 31), date(2024, 1, 1), None)
    with pytest.raises(ValueError, match="format is required"):
        StatsFilter()
    with pytest.raises(ValueError, match="either one format"):
        StatsFilter(format=MatchFormat.ODI, combine_formats=True)
    with pytest.raises(ValueError, match="earlier"):
        StatsFilter(format=MatchFormat.ODI, date_from=date(2024, 2, 1), date_to=date(2024, 1, 1))
    assert StatsFilter(combine_formats=True).formats == ["TEST", "ODI", "T20I"]
