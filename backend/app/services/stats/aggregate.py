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
    TeamRecord,
)
from app.services.stats.rules import PHASE_NAMES, is_credited_to_bowler, phase_for, ratio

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


def matchup(balls: Iterable[Ball], batter_id: str, bowler_id: str) -> Matchup:
    """Deliveries from ``bowler_id`` to ``batter_id`` (regular innings only). Only dismissals
    credited to the bowler count; e.g. a run out off the bowler's delivery does not."""
    m = Matchup(batter_id=batter_id, bowler_id=bowler_id)
    innings: set[int] = set()
    for ball in ordered(balls):
        if ball.innings.is_super_over or ball.batter_id != batter_id or ball.bowler_id != bowler_id:
            continue
        innings.add(ball.innings.innings_id)
        m.runs += ball.runs_batter
        if ball.faced:
            m.balls_faced += 1
            m.dots += ball.runs_batter == 0
        m.fours += ball.is_four
        m.sixes += ball.is_six
        m.dismissals += sum(
            1
            for w in ball.wickets
            if w.player_out_id == batter_id and is_credited_to_bowler(w.kind)
        )
    m.innings = len(innings)
    m.average = ratio(m.runs, m.dismissals)
    m.strike_rate = ratio(m.runs, m.balls_faced, 100)
    return m


def within(day: date, date_from: date | None, date_to: date | None) -> bool:
    return (date_from is None or day >= date_from) and (date_to is None or day <= date_to)
