"""Builders for hand-constructed delivery scenarios used by the statistics unit tests.

These are explicit test inputs (never written to any database); each scenario mirrors how
Cricsheet records the situation.
"""

from datetime import date
from itertools import count

from app.services.stats.models import Ball, Fielder, InningsInfo, WicketEvent

BAT_TEAM, BOWL_TEAM = 1, 2


def innings(
    innings_id: int = 1,
    match_id: int = 1,
    fmt: str = "T20I",
    day: date = date(2024, 1, 1),
    number: int = 1,
    batting_team: int = BAT_TEAM,
    bowling_team: int = BOWL_TEAM,
    venue: int | None = 10,
    **extra,
) -> InningsInfo:
    return InningsInfo(
        innings_id=innings_id,
        match_id=match_id,
        format=fmt,
        start_date=day,
        innings_number=number,
        batting_team_id=batting_team,
        bowling_team_id=bowling_team,
        venue_id=venue,
        **extra,
    )


def out(kind: str, player: str, *fielders: str, substitute: bool = False) -> WicketEvent:
    return WicketEvent(kind, player, tuple(Fielder(f, substitute) for f in fielders))


class Over:
    """Append deliveries to an innings with automatic sequence numbers."""

    def __init__(self, info: InningsInfo, sequence: count | None = None) -> None:
        self.info = info
        self.seq = sequence or count(1)
        self.balls: list[Ball] = []

    def ball(
        self,
        over: int,
        runs: int = 0,
        *,
        batter: str = "A",
        non_striker: str = "B",
        bowler: str = "X",
        wides: int = 0,
        noballs: int = 0,
        byes: int = 0,
        legbyes: int = 0,
        penalty: int = 0,
        non_boundary: bool | None = None,
        wickets: tuple[WicketEvent, ...] = (),
    ) -> Ball:
        extras = wides + noballs + byes + legbyes + penalty
        b = Ball(
            self.info,
            next(self.seq),
            over,
            batter,
            bowler,
            non_striker,
            runs,
            extras,
            runs + extras,
            wides,
            noballs,
            byes,
            legbyes,
            penalty,
            non_boundary,
            wickets,
        )
        self.balls.append(b)
        return b

    def six_dots(self, over: int, bowler: str = "X", batter: str = "A") -> None:
        for _ in range(6):
            self.ball(over, bowler=bowler, batter=batter)
