"""Batting innings and batting summaries (pure functions, no database access)."""

from collections.abc import Collection, Iterable

from app.services.stats.models import Ball, BattingInnings, BattingSummary
from app.services.stats.rules import is_credited_to_bowler, is_dismissal, ratio


def ordered(balls: Iterable[Ball]) -> list[Ball]:
    """Balls in chronological source order: match date, match, innings, delivery sequence."""
    return sorted(
        balls,
        key=lambda b: (
            b.innings.start_date,
            b.innings.match_id,
            b.innings.innings_number,
            b.sequence,
        ),
    )


def batting_innings(
    balls: Iterable[Ball],
    players: Collection[str] | None = None,
    *,
    include_super_overs: bool = False,
    count_non_striker: bool = True,
) -> list[BattingInnings]:
    """One line per (innings, batter), in order of first appearance.

    A player has a batting innings if they were on strike or at the non-striker's end for any
    delivery, or were dismissed (e.g. timed out without facing). ``count_non_striker=False`` is
    used for phase splits, where only balls faced or dismissals inside the phase count.

    The last wicket event for the batter decides the status: a batter who retires hurt and
    later returns and is dismissed is out; one who retires hurt and does not return is not out.
    """
    wanted = None if players is None else set(players)
    lines: dict[tuple[int, str], BattingInnings] = {}

    def line_for(ball: Ball, player_id: str) -> BattingInnings:
        key = (ball.innings.innings_id, player_id)
        if key not in lines:
            lines[key] = BattingInnings(innings=ball.innings, player_id=player_id)
        return lines[key]

    for ball in ordered(balls):
        if ball.innings.is_super_over and not include_super_overs:
            continue
        present = [ball.batter_id] + ([ball.non_striker_id] if count_non_striker else [])
        for player_id in present:
            if wanted is None or player_id in wanted:
                line_for(ball, player_id)
        if wanted is None or ball.batter_id in wanted:
            line = line_for(ball, ball.batter_id)
            line.runs += ball.runs_batter
            if ball.faced:
                line.balls_faced += 1
                if ball.runs_batter == 0:
                    line.dots += 1
            line.fours += ball.is_four
            line.sixes += ball.is_six
        for wicket in ball.wickets:
            if wanted is not None and wicket.player_out_id not in wanted:
                continue
            line = line_for(ball, wicket.player_out_id)
            line.dismissal_kind = wicket.kind
            line.dismissed = is_dismissal(wicket.kind)
            line.dismissal_bowler_id = (
                ball.bowler_id if is_credited_to_bowler(wicket.kind) else None
            )
            line.dismissal_fielder_ids = tuple(f.person_id for f in wicket.fielders)
    return list(lines.values())


def summarise_batting(lines: Iterable[BattingInnings]) -> BattingSummary:
    s = BattingSummary()
    best: BattingInnings | None = None
    for line in lines:
        s.innings += 1
        s.runs += line.runs
        s.balls_faced += line.balls_faced
        s.fours += line.fours
        s.sixes += line.sixes
        s.dots += line.dots
        if line.dismissed:
            s.dismissals += 1
            s.ducks += line.runs == 0
        if line.runs >= 100:
            s.hundreds += 1
        elif line.runs >= 50:
            s.fifties += 1
        # Highest score: most runs; on a tie a not-out innings ranks higher.
        if best is None or (line.runs, line.not_out) > (best.runs, best.not_out):
            best = line
    s.not_outs = s.innings - s.dismissals
    if best is not None:
        s.highest_score, s.highest_score_not_out = best.runs, best.not_out
    s.average = ratio(s.runs, s.dismissals)
    s.strike_rate = ratio(s.runs, s.balls_faced, 100)
    s.dot_ball_percentage = ratio(s.dots, s.balls_faced, 100)
    s.boundary_percentage = ratio(4 * s.fours + 6 * s.sixes, s.runs, 100)
    return s
