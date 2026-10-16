"""Innings scorecards, team totals and fall of wickets (pure functions)."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from app.services.stats.batting import batting_innings, ordered
from app.services.stats.bowling import bowling_innings
from app.services.stats.models import Ball, InningsInfo, Serializable
from app.services.stats.rules import format_overs, is_dismissal, ratio


@dataclass(slots=True)
class BattingRow(Serializable):
    player_id: str
    position: int  # order of first appearance at the crease
    runs: int
    balls_faced: int
    fours: int
    sixes: int
    strike_rate: float | None
    not_out: bool
    dismissal_kind: str | None  # None = not out and never retired
    bowler_id: str | None  # bowler credited with the dismissal, if any
    fielder_ids: tuple[str | None, ...]


@dataclass(slots=True)
class BowlingRow(Serializable):
    player_id: str
    overs: str
    legal_balls: int
    maidens: int
    runs_conceded: int
    wickets: int
    wides: int
    noballs: int
    dots: int
    economy: float | None


@dataclass(slots=True)
class FallOfWicket(Serializable):
    wicket_number: int
    player_out_id: str
    kind: str
    score: int  # team score when the wicket fell (including pre-innings penalty runs)
    over: str  # e.g. "17.4" = fourth legal ball of the 18th over


@dataclass(slots=True)
class Extras(Serializable):
    wides: int = 0
    noballs: int = 0
    byes: int = 0
    legbyes: int = 0
    penalty: int = 0  # penalty runs awarded on deliveries

    @property
    def total(self) -> int:
        return self.wides + self.noballs + self.byes + self.legbyes + self.penalty


@dataclass(slots=True)
class InningsScorecard(Serializable):
    innings_id: int
    match_id: int
    innings_number: int
    batting_team_id: int
    bowling_team_id: int
    is_super_over: bool
    declared: bool
    forfeited: bool
    total: int  # all runs including penalty runs awarded before/after the innings
    wickets: int  # dismissals, excluding retired hurt / retired not out
    legal_balls: int
    overs: str
    run_rate: float | None
    extras: Extras
    extras_total: int
    penalty_runs_pre: int | None
    penalty_runs_post: int | None
    target_runs: int | None
    target_overs: Decimal | None
    batting: list[BattingRow] = field(default_factory=list)
    did_not_bat: list[str] = field(default_factory=list)
    bowling: list[BowlingRow] = field(default_factory=list)
    fall_of_wickets: list[FallOfWicket] = field(default_factory=list)


def innings_scorecard(
    info: InningsInfo, balls: Iterable[Ball], squad: Sequence[str] | None = None
) -> InningsScorecard:
    """Scorecard for one innings. ``squad`` (the batting team's listed players, in order) is
    used for 'did not bat'; without it that list is empty (unknown, not 'nobody')."""
    innings_balls = [b for b in ordered(balls) if b.innings.innings_id == info.innings_id]
    pre = info.penalty_runs_pre or 0
    post = info.penalty_runs_post or 0

    extras = Extras()
    score = pre
    legal_in_over = 0
    current_over = None
    wickets = 0
    fow: list[FallOfWicket] = []
    legal_balls = 0
    for ball in innings_balls:
        extras.wides += ball.wides
        extras.noballs += ball.noballs
        extras.byes += ball.byes
        extras.legbyes += ball.legbyes
        extras.penalty += ball.penalty
        score += ball.runs_total
        if ball.over_number != current_over:
            current_over, legal_in_over = ball.over_number, 0
        if ball.is_legal:
            legal_in_over += 1
            legal_balls += 1
        for wicket in ball.wickets:
            if not is_dismissal(wicket.kind):
                continue
            wickets += 1
            fow.append(
                FallOfWicket(
                    wickets,
                    wicket.player_out_id,
                    wicket.kind,
                    score,
                    f"{ball.over_number}.{legal_in_over}",
                )
            )

    total = score + post
    lines = batting_innings(innings_balls, include_super_overs=True)
    batting = [
        BattingRow(
            player_id=line.player_id,
            position=position,
            runs=line.runs,
            balls_faced=line.balls_faced,
            fours=line.fours,
            sixes=line.sixes,
            strike_rate=ratio(line.runs, line.balls_faced, 100),
            not_out=line.not_out,
            dismissal_kind=line.dismissal_kind,
            bowler_id=line.dismissal_bowler_id,
            fielder_ids=line.dismissal_fielder_ids,
        )
        for position, line in enumerate(lines, start=1)
    ]
    batted = {row.player_id for row in batting}
    bowling = [
        BowlingRow(
            player_id=line.player_id,
            overs=format_overs(line.legal_balls, info.balls_per_over),
            legal_balls=line.legal_balls,
            maidens=line.maidens,
            runs_conceded=line.runs_conceded,
            wickets=line.wickets,
            wides=line.wides,
            noballs=line.noballs,
            dots=line.dots,
            economy=ratio(line.runs_conceded, line.legal_balls, info.balls_per_over),
        )
        for line in bowling_innings(innings_balls, include_super_overs=True)
    ]
    return InningsScorecard(
        innings_id=info.innings_id,
        match_id=info.match_id,
        innings_number=info.innings_number,
        batting_team_id=info.batting_team_id,
        bowling_team_id=info.bowling_team_id,
        is_super_over=info.is_super_over,
        declared=info.declared,
        forfeited=info.forfeited,
        total=total,
        wickets=wickets,
        legal_balls=legal_balls,
        overs=format_overs(legal_balls, info.balls_per_over),
        run_rate=ratio(total, legal_balls, info.balls_per_over),
        extras=extras,
        extras_total=extras.total,
        penalty_runs_pre=info.penalty_runs_pre,
        penalty_runs_post=info.penalty_runs_post,
        target_runs=info.target_runs,
        target_overs=info.target_overs,
        batting=batting,
        did_not_bat=[p for p in (squad or []) if p not in batted],
        bowling=bowling,
        fall_of_wickets=fow,
    )
