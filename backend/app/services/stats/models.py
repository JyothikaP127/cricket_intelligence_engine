"""Plain data types for the statistics engine.

Inputs (``InningsInfo``, ``Ball``, ``WicketEvent``, ``Fielder``) mirror the stored Cricsheet data
and can be built by hand in unit tests. Outputs are dataclasses whose rate fields are ``None``
when the statistic cannot be calculated (zero denominator or no data) — never 0.
"""

from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class Fielder:
    person_id: str | None  # None only for unnamed substitutes
    is_substitute: bool = False


@dataclass(frozen=True, slots=True)
class WicketEvent:
    kind: str
    player_out_id: str
    fielders: tuple[Fielder, ...] = ()


@dataclass(frozen=True, slots=True)
class InningsInfo:
    innings_id: int
    match_id: int
    format: str
    start_date: date
    innings_number: int
    batting_team_id: int
    bowling_team_id: int
    venue_id: int | None = None
    is_super_over: bool = False
    balls_per_over: int = 6
    miscounted_overs: frozenset[int] = frozenset()  # 0-based overs the source marks miscounted
    penalty_runs_pre: int | None = None
    penalty_runs_post: int | None = None
    declared: bool = False
    forfeited: bool = False
    target_runs: int | None = None
    target_overs: Decimal | None = None


@dataclass(frozen=True, slots=True)
class Ball:
    innings: InningsInfo
    sequence: int
    over_number: int  # 0-based
    batter_id: str
    bowler_id: str
    non_striker_id: str
    runs_batter: int
    runs_extras: int
    runs_total: int
    wides: int = 0
    noballs: int = 0
    byes: int = 0
    legbyes: int = 0
    penalty: int = 0
    non_boundary: bool | None = None
    wickets: tuple[WicketEvent, ...] = ()

    @property
    def is_legal(self) -> bool:
        """Counts towards the over (not a wide or a no-ball)."""
        return self.wides == 0 and self.noballs == 0

    @property
    def faced(self) -> bool:
        """Counts as a ball faced by the batter (everything except wides)."""
        return self.wides == 0

    @property
    def bowler_runs(self) -> int:
        """Runs charged to the bowler: off the bat + wides + no-ball penalties."""
        return self.runs_batter + self.wides + self.noballs

    @property
    def is_four(self) -> bool:
        return self.runs_batter == 4 and not self.non_boundary

    @property
    def is_six(self) -> bool:
        return self.runs_batter == 6 and not self.non_boundary


class Serializable:
    __slots__ = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)  # type: ignore[call-overload]


# --- per-innings lines --------------------------------------------------------------------


@dataclass(slots=True)
class BattingInnings(Serializable):
    innings: InningsInfo
    player_id: str
    runs: int = 0
    balls_faced: int = 0
    fours: int = 0
    sixes: int = 0
    dots: int = 0
    dismissed: bool = False
    # Last wicket event for this batter in the innings (e.g. 'caught', 'retired hurt'); None if
    # they were never out or retired.
    dismissal_kind: str | None = None
    dismissal_bowler_id: str | None = None  # only for kinds credited to the bowler
    dismissal_fielder_ids: tuple[str | None, ...] = ()

    @property
    def not_out(self) -> bool:
        return not self.dismissed


@dataclass(slots=True)
class BowlingInnings(Serializable):
    innings: InningsInfo
    player_id: str
    deliveries: int = 0  # including wides and no-balls
    legal_balls: int = 0
    runs_conceded: int = 0
    wickets: int = 0
    maidens: int = 0
    wides: int = 0  # wide deliveries
    noballs: int = 0  # no-ball deliveries
    dots: int = 0
    fours_conceded: int = 0
    sixes_conceded: int = 0


@dataclass(slots=True)
class FieldingRecord(Serializable):
    catches: int = 0  # as a player in the XI (includes caught-and-bowled)
    caught_and_bowled: int = 0
    stumpings: int = 0
    run_out_involvements: int = 0
    catches_as_substitute: int = 0  # reported separately; not in `catches`
    stumpings_as_substitute: int = 0
    run_outs_as_substitute: int = 0


# --- summaries -----------------------------------------------------------------------------


@dataclass(slots=True)
class BattingSummary(Serializable):
    innings: int = 0
    not_outs: int = 0
    dismissals: int = 0
    runs: int = 0
    balls_faced: int = 0
    fours: int = 0
    sixes: int = 0
    dots: int = 0
    highest_score: int | None = None
    highest_score_not_out: bool | None = None
    fifties: int = 0
    hundreds: int = 0
    ducks: int = 0
    average: float | None = None
    strike_rate: float | None = None
    dot_ball_percentage: float | None = None
    boundary_percentage: float | None = None  # share of runs scored in 4s and 6s


@dataclass(slots=True)
class BowlingSummary(Serializable):
    innings: int = 0
    deliveries: int = 0
    legal_balls: int = 0
    overs: str = "0.0"
    runs_conceded: int = 0
    wickets: int = 0
    maidens: int = 0
    wides: int = 0
    noballs: int = 0
    dots: int = 0
    best_innings_wickets: int | None = None
    best_innings_runs: int | None = None
    best_match_wickets: int | None = None
    best_match_runs: int | None = None
    four_wicket_innings: int = 0  # exactly four
    five_wicket_innings: int = 0  # five or more
    average: float | None = None
    economy: float | None = None
    strike_rate: float | None = None
    dot_ball_percentage: float | None = None


@dataclass(slots=True)
class TeamRecord(Serializable):
    """Results of the player's TEAM in a set of matches (not an individual statistic)."""

    matches: int = 0
    won: int = 0
    lost: int = 0
    tied: int = 0
    drawn: int = 0
    no_result: int = 0
    super_over_wins: int = 0  # tied matches won in a super over / bowl-out (also in `tied`)


@dataclass(slots=True)
class MatchupFigures(Serializable):
    """Batter v bowler figures for a set of deliveries (bowler to batter, batter on strike).

    The batter's side follows the batting rules (runs off the bat; balls faced exclude wides),
    the bowler's side the bowling rules (runs conceded = off the bat + wides + no-balls; byes,
    leg-byes and penalty runs are not charged). Rates are ``None`` when undefined.
    """

    # Batter
    runs: int = 0
    balls_faced: int = 0
    fours: int = 0
    sixes: int = 0
    dots: int = 0  # balls faced with no runs off the bat
    # Bowler
    deliveries: int = 0  # including wides and no-balls
    legal_balls: int = 0
    runs_conceded: int = 0
    wides: int = 0  # wide deliveries
    noballs: int = 0  # no-ball deliveries
    bowler_dots: int = 0  # legal balls with no runs charged to the bowler
    byes: int = 0  # runs, not charged to the bowler
    legbyes: int = 0
    penalty_runs: int = 0
    # Dismissals of the batter on these deliveries
    dismissals: int = 0  # credited to this bowler (= the bowler's wickets in the matchup)
    dismissal_kinds: dict[str, int] = field(default_factory=dict)  # credited, by kind
    other_dismissals: dict[str, int] = field(default_factory=dict)  # not credited (e.g. run out)
    # Rates
    average: float | None = None  # runs / dismissals
    strike_rate: float | None = None  # 100 * runs / balls faced
    dot_ball_percentage: float | None = None  # 100 * dots / balls faced
    overs: str = "0.0"
    economy: float | None = None  # runs conceded / (legal balls / balls per over)
    bowling_average: float | None = None  # runs conceded / dismissals
    bowling_strike_rate: float | None = None  # legal balls / dismissals
    bowler_dot_ball_percentage: float | None = None  # 100 * bowler dots / legal balls


@dataclass(slots=True, kw_only=True)
class MatchupInnings(MatchupFigures):
    innings: InningsInfo


@dataclass(slots=True, kw_only=True)
class MatchupMatch(MatchupFigures):
    match_id: int
    format: str
    start_date: date
    batting_team_id: int  # the batter's team
    bowling_team_id: int  # the bowler's team
    venue_id: int | None
    innings: list[MatchupInnings] = field(default_factory=list)


@dataclass(slots=True, kw_only=True)
class Matchup(MatchupFigures):
    batter_id: str
    bowler_id: str
    innings: int = 0  # innings in which the bowler bowled at least one delivery to the batter
    matches: int = 0
    first_match_date: date | None = None
    last_match_date: date | None = None
    super_over_deliveries_excluded: int = 0
    by_match: list[MatchupMatch] = field(default_factory=list)  # oldest first


@dataclass(slots=True)
class Appearance:
    """One match the player was listed in (``match_players``)."""

    match_id: int
    format: str
    start_date: date
    team_id: int
    opponent_id: int
    venue_id: int | None
    outcome_winner_id: int | None
    outcome_result: str | None
    outcome_eliminator_id: int | None = None
    outcome_bowl_out_id: int | None = None


@dataclass(slots=True)
class MatchPerformance(Serializable):
    match_id: int
    format: str
    start_date: date
    team_id: int
    opponent_id: int
    venue_id: int | None
    team_result: str  # won | lost | tied | drawn | no result
    batting: list[BattingInnings] = field(default_factory=list)  # empty = did not bat
    bowling: list[BowlingInnings] = field(default_factory=list)  # empty = did not bowl
