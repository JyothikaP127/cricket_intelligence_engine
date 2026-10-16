"""Bowling innings and bowling summaries (pure functions, no database access)."""

from collections import defaultdict
from collections.abc import Collection, Iterable

from app.services.stats.batting import ordered
from app.services.stats.models import Ball, BowlingInnings, BowlingSummary, InningsInfo
from app.services.stats.rules import format_overs, is_credited_to_bowler, ratio


def is_complete_over(over_balls: list[Ball], info: InningsInfo) -> bool:
    """An over is complete when it has ``balls_per_over`` legal balls, or the source marks it
    as miscounted by the umpire (``miscounted_overs``: a 5- or 7-ball over that was called)."""
    legal = sum(b.is_legal for b in over_balls)
    return legal >= info.balls_per_over or over_balls[0].over_number in info.miscounted_overs


def maiden_bowler(over_balls: list[Ball], info: InningsInfo) -> str | None:
    """The bowler credited with a maiden for this over, if any.

    A maiden is a complete over bowled entirely by one bowler in which no runs are charged to
    the bowler (byes and leg-byes do not spoil a maiden; wides and no-balls do). An over shared
    by two bowlers (e.g. injury mid-over) is not a maiden for either.
    """
    bowlers = {b.bowler_id for b in over_balls}
    if len(bowlers) != 1 or not is_complete_over(over_balls, info):
        return None
    if any(b.bowler_runs for b in over_balls):
        return None
    return bowlers.pop()


def bowling_innings(
    balls: Iterable[Ball],
    players: Collection[str] | None = None,
    *,
    include_super_overs: bool = False,
) -> list[BowlingInnings]:
    """One line per (innings, bowler), in order of first delivery.

    For correct maidens the input must contain every ball of each over the bowler bowled.
    """
    wanted = None if players is None else set(players)
    lines: dict[tuple[int, str], BowlingInnings] = {}
    overs: dict[tuple[int, int], list[Ball]] = defaultdict(list)

    for ball in ordered(balls):
        info = ball.innings
        if info.is_super_over and not include_super_overs:
            continue
        overs[(info.innings_id, ball.over_number)].append(ball)
        if wanted is not None and ball.bowler_id not in wanted:
            continue
        key = (info.innings_id, ball.bowler_id)
        line = lines.get(key)
        if line is None:
            line = lines[key] = BowlingInnings(innings=info, player_id=ball.bowler_id)
        line.deliveries += 1
        line.legal_balls += ball.is_legal
        line.runs_conceded += ball.bowler_runs
        line.wides += ball.wides > 0
        line.noballs += ball.noballs > 0
        line.dots += ball.is_legal and ball.bowler_runs == 0
        line.fours_conceded += ball.is_four
        line.sixes_conceded += ball.is_six
        line.wickets += sum(is_credited_to_bowler(w.kind) for w in ball.wickets)

    for (innings_id, _over), over_balls in overs.items():
        bowler = maiden_bowler(over_balls, over_balls[0].innings)
        if bowler is not None and (innings_id, bowler) in lines:
            lines[(innings_id, bowler)].maidens += 1
    return list(lines.values())


def summarise_bowling(lines: Iterable[BowlingInnings]) -> BowlingSummary:
    s = BowlingSummary()
    by_match: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    best: tuple[int, int] | None = None
    balls_per_over = 6
    for line in lines:
        balls_per_over = line.innings.balls_per_over
        s.innings += 1
        s.deliveries += line.deliveries
        s.legal_balls += line.legal_balls
        s.runs_conceded += line.runs_conceded
        s.wickets += line.wickets
        s.maidens += line.maidens
        s.wides += line.wides
        s.noballs += line.noballs
        s.dots += line.dots
        if line.wickets == 4:
            s.four_wicket_innings += 1
        elif line.wickets >= 5:
            s.five_wicket_innings += 1
        # Best figures: most wickets, then fewest runs.
        if best is None or (line.wickets, -line.runs_conceded) > (best[0], -best[1]):
            best = (line.wickets, line.runs_conceded)
        totals = by_match[line.innings.match_id]
        totals[0] += line.wickets
        totals[1] += line.runs_conceded
    if best is not None:
        s.best_innings_wickets, s.best_innings_runs = best
        w, r = max(by_match.values(), key=lambda t: (t[0], -t[1]))
        s.best_match_wickets, s.best_match_runs = w, r
    s.overs = format_overs(s.legal_balls, balls_per_over)
    s.average = ratio(s.runs_conceded, s.wickets)
    s.economy = ratio(s.runs_conceded, s.legal_balls, balls_per_over)
    s.strike_rate = ratio(s.legal_balls, s.wickets)
    s.dot_ball_percentage = ratio(s.dots, s.legal_balls, 100)
    return s
