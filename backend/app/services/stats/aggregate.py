"""Splits, recent form, team records and matchups (pure functions)."""

from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable
from datetime import date

from app.services.stats.batting import batting_innings, ordered, summarise_batting
from app.services.stats.bowling import bowling_innings, summarise_bowling
from app.services.stats.models import (
    Appearance,
    Ball,
    BattingInnings,
    BattingSummary,
    BowlingInnings,
    BowlingSummary,
    MatchPerformance,
    Matchup,
    MatchupFigures,
    MatchupInnings,
    MatchupMatch,
    TeamRecord,
)
from app.services.stats.rules import (
    PHASE_NAMES,
    format_overs,
    is_credited_to_bowler,
    is_dismissal,
    phase_for,
    ratio,
)

# --- grouping keys (batting: the opponent is the bowling side; bowling: the batting side) -----

BATTING_KEYS: dict[str, Callable[[BattingInnings], Hashable]] = {
    "opponent": lambda line: line.innings.bowling_team_id,
    "venue": lambda line: line.innings.venue_id,
    "innings_number": lambda line: line.innings.innings_number,
    "year": lambda line: line.innings.start_date.year,
    "format": lambda line: line.innings.format,
}
BOWLING_KEYS: dict[str, Callable[[BowlingInnings], Hashable]] = {
    "opponent": lambda line: line.innings.batting_team_id,
    "venue": lambda line: line.innings.venue_id,
    "innings_number": lambda line: line.innings.innings_number,
    "year": lambda line: line.innings.start_date.year,
    "format": lambda line: line.innings.format,
}


def split_batting(lines: Iterable[BattingInnings], by: str) -> dict[Hashable, BattingSummary]:
    groups: dict[Hashable, list[BattingInnings]] = defaultdict(list)
    for line in lines:
        groups[BATTING_KEYS[by](line)].append(line)
    return {key: summarise_batting(group) for key, group in groups.items()}


def split_bowling(lines: Iterable[BowlingInnings], by: str) -> dict[Hashable, BowlingSummary]:
    groups: dict[Hashable, list[BowlingInnings]] = defaultdict(list)
    for line in lines:
        groups[BOWLING_KEYS[by](line)].append(line)
    return {key: summarise_bowling(group) for key, group in groups.items()}


def phase_splits(
    balls: Iterable[Ball], player_id: str
) -> dict[str, tuple[BattingSummary, BowlingSummary]]:
    """Batting and bowling by limited-overs phase. Tests (and overs outside the defined ranges)
    are excluded, so the result is empty for Test-only input.

    Within a phase a batting innings counts only if the batter faced a ball or was dismissed in
    that phase; dismissals count in the phase of the wicket ball.
    """
    by_phase: dict[str, list[Ball]] = defaultdict(list)
    for ball in balls:
        phase = phase_for(ball.innings.format, ball.over_number)
        if phase is not None:
            by_phase[phase].append(ball)
    result = {}
    for phase in PHASE_NAMES:
        phase_balls = by_phase.get(phase, [])
        batting = batting_innings(phase_balls, {player_id}, count_non_striker=False)
        bowling = bowling_innings(phase_balls, {player_id})
        result[phase] = (summarise_batting(batting), summarise_bowling(bowling))
    return result


# --- team results ------------------------------------------------------------------------------


def team_result(appearance: Appearance) -> str:
    if appearance.outcome_winner_id is not None:
        return "won" if appearance.outcome_winner_id == appearance.team_id else "lost"
    return {"draw": "drawn", "tie": "tied", "no result": "no result"}.get(
        appearance.outcome_result or "", "unknown"
    )


def team_record(appearances: Iterable[Appearance]) -> TeamRecord:
    record = TeamRecord()
    for a in appearances:
        record.matches += 1
        result = team_result(a)
        if result == "won":
            record.won += 1
        elif result == "lost":
            record.lost += 1
        elif result == "tied":
            record.tied += 1
            if a.team_id in (a.outcome_eliminator_id, a.outcome_bowl_out_id):
                record.super_over_wins += 1
        elif result == "drawn":
            record.drawn += 1
        elif result == "no result":
            record.no_result += 1
    return record


# --- recent form ---------------------------------------------------------------------------------


def recent_form(
    appearances: Iterable[Appearance],
    batting: Iterable[BattingInnings],
    bowling: Iterable[BowlingInnings],
    limit: int = 10,
) -> list[MatchPerformance]:
    """The player's last ``limit`` matches, oldest first, with every innings they batted or
    bowled in. A match with no batting line means 'did not bat' (not a score of 0)."""
    bat: dict[int, list[BattingInnings]] = defaultdict(list)
    bowl: dict[int, list[BowlingInnings]] = defaultdict(list)
    for line in batting:
        bat[line.innings.match_id].append(line)
    for line in bowling:
        bowl[line.innings.match_id].append(line)
    chosen = sorted(appearances, key=lambda a: (a.start_date, a.match_id))[-limit:] if limit else []
    return [
        MatchPerformance(
            match_id=a.match_id,
            format=a.format,
            start_date=a.start_date,
            team_id=a.team_id,
            opponent_id=a.opponent_id,
            venue_id=a.venue_id,
            team_result=team_result(a),
            batting=sorted(bat.get(a.match_id, []), key=lambda line: line.innings.innings_number),
            bowling=sorted(bowl.get(a.match_id, []), key=lambda line: line.innings.innings_number),
        )
        for a in chosen
    ]


# --- batter v bowler -----------------------------------------------------------------------------


def _add_matchup_ball(fig: MatchupFigures, ball: Ball, batter_id: str) -> None:
    """Add one delivery (bowler to batter, batter on strike) using the batting and bowling
    rules of ``Ball`` (balls faced exclude wides; runs conceded exclude byes, leg-byes and
    penalty runs)."""
    fig.runs += ball.runs_batter
    if ball.faced:
        fig.balls_faced += 1
        fig.dots += ball.runs_batter == 0
    fig.fours += ball.is_four
    fig.sixes += ball.is_six
    fig.deliveries += 1
    fig.legal_balls += ball.is_legal
    fig.runs_conceded += ball.bowler_runs
    fig.wides += ball.wides > 0
    fig.noballs += ball.noballs > 0
    fig.bowler_dots += ball.is_legal and ball.bowler_runs == 0
    fig.byes += ball.byes
    fig.legbyes += ball.legbyes
    fig.penalty_runs += ball.penalty
    for w in ball.wickets:
        if w.player_out_id != batter_id:
            continue
        if is_credited_to_bowler(w.kind):
            fig.dismissals += 1
            fig.dismissal_kinds[w.kind] = fig.dismissal_kinds.get(w.kind, 0) + 1
        elif is_dismissal(w.kind):  # e.g. run out: out, but not the bowler's wicket
            fig.other_dismissals[w.kind] = fig.other_dismissals.get(w.kind, 0) + 1


def _finish_matchup(fig: MatchupFigures, balls_per_over: int) -> None:
    fig.average = ratio(fig.runs, fig.dismissals)
    fig.strike_rate = ratio(fig.runs, fig.balls_faced, 100)
    fig.dot_ball_percentage = ratio(fig.dots, fig.balls_faced, 100)
    fig.overs = format_overs(fig.legal_balls, balls_per_over)
    fig.economy = ratio(fig.runs_conceded, fig.legal_balls, balls_per_over)
    fig.bowling_average = ratio(fig.runs_conceded, fig.dismissals)
    fig.bowling_strike_rate = ratio(fig.legal_balls, fig.dismissals)
    fig.bowler_dot_ball_percentage = ratio(fig.bowler_dots, fig.legal_balls, 100)


def matchup(
    balls: Iterable[Ball], batter_id: str, bowler_id: str, phase: str | None = None
) -> Matchup:
    """Deliveries from ``bowler_id`` to ``batter_id`` while the batter was on strike, in regular
    innings (super-over deliveries are counted in ``super_over_deliveries_excluded`` only).

    Only dismissals credited to the bowler count as the bowler's wickets; other dismissals of
    the batter on these deliveries (e.g. run out) are reported separately in
    ``other_dismissals``. ``phase`` keeps only deliveries in that limited-overs phase.
    Totals, per-match and per-innings figures are built from the same deliveries.
    """
    m = Matchup(batter_id=batter_id, bowler_id=bowler_id)
    matches: dict[int, MatchupMatch] = {}
    lines: dict[int, MatchupInnings] = {}
    balls_per_over = 6
    for ball in ordered(balls):
        if ball.batter_id != batter_id or ball.bowler_id != bowler_id:
            continue
        info = ball.innings
        if info.is_super_over:
            m.super_over_deliveries_excluded += 1
            continue
        if phase is not None and phase_for(info.format, ball.over_number) != phase:
            continue
        match = matches.get(info.match_id)
        if match is None:
            match = matches[info.match_id] = MatchupMatch(
                match_id=info.match_id,
                format=info.format,
                start_date=info.start_date,
                batting_team_id=info.batting_team_id,
                bowling_team_id=info.bowling_team_id,
                venue_id=info.venue_id,
            )
        line = lines.get(info.innings_id)
        if line is None:
            line = lines[info.innings_id] = MatchupInnings(innings=info)
            match.innings.append(line)
        for fig in (m, match, line):
            _add_matchup_ball(fig, ball, batter_id)
        balls_per_over = info.balls_per_over
    for line in lines.values():
        _finish_matchup(line, line.innings.balls_per_over)
    for match in matches.values():
        _finish_matchup(match, match.innings[0].innings.balls_per_over)
    _finish_matchup(m, balls_per_over)
    m.by_match = list(matches.values())
    m.innings = len(lines)
    m.matches = len(matches)
    if m.by_match:
        m.first_match_date = m.by_match[0].start_date
        m.last_match_date = m.by_match[-1].start_date
    return m


def within(day: date, date_from: date | None, date_to: date | None) -> bool:
    return (date_from is None or day >= date_from) and (date_to is None or day <= date_to)
