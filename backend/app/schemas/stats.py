"""Response models for the statistics API (v1).

Conventions:
- IDs: players use the stable 8-character Cricsheet ID; matches use the Cricsheet match ID;
  teams and venues use this database's integer IDs (see /teams and /venues).
- Rates (average, strike rate, economy, ...) are ``null`` when they cannot be calculated (e.g.
  no dismissals). Counts are integers; 0 means it genuinely did not happen in the covered data.
- ``format`` values are ``test``, ``odi``, ``t20i`` (and ``all`` only for an explicit combined
  aggregate).
"""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.meta import DataSource


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- shared --------------------------------------------------------------------------------------


class PlayerRef(ApiModel):
    id: str = Field(description="Stable Cricsheet person ID")
    name: str = Field(description="Display name (Cricsheet unique name)")


class PlayerPhoto(ApiModel):
    """A freely licensed photo from Wikimedia Commons, matched to the player by ESPNcricinfo ID
    through Wikidata. Show the attribution (author, licence, file page) wherever it is used."""

    thumbnail_url: str = Field(description="Wikimedia thumbnail (330 px wide)")
    file_page_url: str = Field(description="Commons file page (source and full licence)")
    author: str | None = Field(description="Author as given on Commons (plain text)")
    license: str = Field(description="Licence short name, e.g. 'CC BY-SA 4.0'")
    license_url: str | None
    wikidata_id: str = Field(description="Wikidata item the photo was taken from")
    source: str = "Wikimedia Commons"


class TeamRef(ApiModel):
    id: int
    name: str


class VenueRef(ApiModel):
    id: int
    name: str
    city: str | None = None


class FormatCoverage(ApiModel):
    format: str
    matches: int
    first_match_date: date | None
    last_match_date: date | None


class Coverage(ApiModel):
    """What the statistics are based on. Not a complete career record."""

    dataset: list[FormatCoverage] = Field(description="Imported matches per format")
    requested_from: date | None = Field(
        default=None,
        description="Earliest match start date requested by the international imports (the "
        "target; IPL-only imports are not counted). The "
        "earliest date actually available per format is dataset[].first_match_date, which can "
        "be later because Cricsheet has no earlier ball-by-ball data. null = no lower bound was "
        "requested, or nothing has been imported.",
    )
    notes: list[str]


class Pagination(ApiModel):
    page: int
    page_size: int
    total: int
    total_pages: int
    has_next: bool


class AppliedFilters(ApiModel):
    """The filters actually applied (echoed back so results are never ambiguous)."""

    format: str = Field(
        description="test | odi | t20i | ipl, or 'all' (the three international formats; "
        "IPL is never included in 'all')"
    )
    combined: bool = False
    date_from: date | None = Field(None, alias="from", serialization_alias="from")
    date_to: date | None = Field(None, alias="to", serialization_alias="to")
    season: int | None = Field(None, description="IPL season (year played), if filtered")
    team: TeamRef | None = Field(None, description="The player's own team, if filtered")
    opponent: TeamRef | None = None
    venue: VenueRef | None = None
    innings: int | None = None
    phase: str | None = None
    date_rule: str = "match start date, inclusive"


class Sample(ApiModel):
    """Sample size behind the numbers (compare these before comparing rates)."""

    matches: int
    batting_innings: int
    bowling_innings: int
    first_match_date: date | None
    last_match_date: date | None


# --- statistics ----------------------------------------------------------------------------------


class BattingStats(ApiModel):
    innings: int
    not_outs: int
    dismissals: int
    runs: int
    balls_faced: int
    fours: int
    sixes: int
    dots: int
    highest_score: int | None
    highest_score_not_out: bool | None
    fifties: int
    hundreds: int
    ducks: int
    average: float | None
    strike_rate: float | None
    dot_ball_percentage: float | None
    boundary_percentage: float | None


class BowlingStats(ApiModel):
    innings: int
    deliveries: int
    legal_balls: int
    overs: str
    runs_conceded: int
    wickets: int
    maidens: int
    wides: int
    noballs: int
    dots: int
    best_innings_wickets: int | None
    best_innings_runs: int | None
    best_match_wickets: int | None
    best_match_runs: int | None
    four_wicket_innings: int
    five_wicket_innings: int
    average: float | None
    economy: float | None
    strike_rate: float | None
    dot_ball_percentage: float | None


class FieldingStats(ApiModel):
    catches: int
    caught_and_bowled: int
    stumpings: int
    run_out_involvements: int
    catches_as_substitute: int
    stumpings_as_substitute: int
    run_outs_as_substitute: int


class TeamRecordStats(ApiModel):
    """Results of the player's team in the matches counted (not an individual statistic)."""

    matches: int
    won: int
    lost: int
    tied: int
    drawn: int
    no_result: int
    super_over_wins: int


class FormatStats(ApiModel):
    format: str
    sample: Sample
    batting: BattingStats
    bowling: BowlingStats
    fielding: FieldingStats
    team_record: TeamRecordStats


class PlayerStatsResponse(ApiModel):
    player: PlayerRef
    filters: AppliedFilters
    results: list[FormatStats] = Field(description="One entry per format (never mixed)")
    coverage: Coverage
    source: DataSource


# --- search / profile ----------------------------------------------------------------------------


class PlayerSearchResult(ApiModel):
    id: str
    name: str = Field(description="Name as used in match data (not unique)")
    unique_name: str
    matched_on: str = Field(description="id | identifier | alias")
    matched_value: str
    match_quality: str = Field(description="exact | prefix | contains")
    formats: list[str]
    matches: int
    last_match_date: date | None
    photo: PlayerPhoto | None = Field(default=None, description="Verified photo, if any")


class PlayerSearchResponse(ApiModel):
    query: str
    items: list[PlayerSearchResult]
    pagination: Pagination
    source: DataSource


class FormatAppearanceOut(ApiModel):
    format: str
    matches: int
    first_match_date: date
    last_match_date: date
    teams: list[str]
    team_refs: list[TeamRef] = Field(
        default_factory=list, description="The same teams with IDs (for the 'team' filter)"
    )


class PlayerProfileResponse(ApiModel):
    id: str
    name: str
    unique_name: str
    in_register: bool
    aliases: list[str]
    identifiers: dict[str, str] = Field(description="External IDs, e.g. {'cricinfo': '253802'}")
    formats: list[FormatAppearanceOut] = Field(description="Formats with imported matches")
    photo: PlayerPhoto | None = Field(default=None, description="Verified photo, if any")
    coverage: Coverage
    source: DataSource


# --- splits, form, history -----------------------------------------------------------------------


class SplitRowOut(ApiModel):
    key: str | int | None = Field(description="Team/venue ID, innings number, year or phase")
    label: str | None = Field(description="Team or venue name, phase name, ...")
    batting: BattingStats
    bowling: BowlingStats


class SplitsResponse(ApiModel):
    player: PlayerRef
    by: str
    filters: AppliedFilters
    available: bool
    note: str | None
    rows: list[SplitRowOut]
    coverage: Coverage
    source: DataSource


class InningsBatting(ApiModel):
    innings_number: int
    runs: int
    balls_faced: int
    fours: int
    sixes: int
    not_out: bool
    dismissal_kind: str | None
    strike_rate: float | None


class InningsBowling(ApiModel):
    innings_number: int
    overs: str
    legal_balls: int
    maidens: int
    runs_conceded: int
    wickets: int
    wides: int
    noballs: int
    economy: float | None


class MatchPerformanceOut(ApiModel):
    match_id: str = Field(description="Cricsheet match ID")
    format: str
    start_date: date
    team: TeamRef
    opponent: TeamRef
    venue: VenueRef | None
    team_result: str
    did_not_bat: bool
    did_not_bowl: bool
    batting: list[InningsBatting]
    bowling: list[InningsBowling]


class MatchHistoryResponse(ApiModel):
    player: PlayerRef
    filters: AppliedFilters
    order: str
    items: list[MatchPerformanceOut]
    pagination: Pagination
    coverage: Coverage
    source: DataSource


class RecentFormResponse(ApiModel):
    player: PlayerRef
    filters: AppliedFilters
    order: str = Field("oldest_first", description="Items are in chronological order")
    limit: int
    items: list[MatchPerformanceOut]
    coverage: Coverage
    source: DataSource


# --- comparison and matchups ---------------------------------------------------------------------


class ComparisonSideOut(ApiModel):
    player: PlayerRef
    photo: PlayerPhoto | None = Field(default=None, description="Verified photo, if any")
    sample: Sample
    batting: BattingStats
    bowling: BowlingStats
    fielding: FieldingStats | None = Field(description="null when a phase filter is applied")
    team_record: TeamRecordStats


class ComparisonResponse(ApiModel):
    filters: AppliedFilters = Field(description="Applied identically to both players")
    players: list[ComparisonSideOut] = Field(min_length=2, max_length=2)
    notes: list[str]
    coverage: Coverage
    source: DataSource


class MatchupStats(ApiModel):
    innings: int
    balls_faced: int
    runs: int
    dismissals: int = Field(description="Dismissals of the batter credited to this bowler")
    fours: int
    sixes: int
    dots: int
    average: float | None
    strike_rate: float | None


class MatchupBatting(ApiModel):
    """The batter's scoring off this bowler (batting rules)."""

    runs: int = Field(description="Runs off the bat (byes, leg-byes and extras excluded)")
    balls_faced: int = Field(description="Deliveries faced, excluding wides")
    strike_rate: float | None = Field(description="100 * runs / balls faced")
    fours: int
    sixes: int
    dots: int = Field(description="Balls faced with no runs off the bat")
    dot_ball_percentage: float | None
    average: float | None = Field(description="Runs / dismissals credited to this bowler")


class MatchupExtras(ApiModel):
    """Runs on these deliveries that are NOT charged to the bowler or credited to the batter."""

    byes: int
    legbyes: int
    penalty_runs: int


class MatchupBowling(ApiModel):
    """The bowler's figures against this batter (bowling rules)."""

    deliveries: int = Field(description="All deliveries, including wides and no-balls")
    legal_balls: int
    overs: str = Field(description="Legal balls as overs.balls")
    runs_conceded: int = Field(description="Runs off the bat + wides + no-balls")
    wickets: int = Field(description="Dismissals of this batter credited to the bowler")
    economy: float | None = Field(description="Runs conceded per over (legal balls)")
    average: float | None = Field(description="Runs conceded / wickets; null with no wickets")
    strike_rate: float | None = Field(description="Legal balls / wickets; null with no wickets")
    wides: int = Field(description="Wide deliveries")
    noballs: int = Field(description="No-ball deliveries")
    dots: int = Field(description="Legal balls with no runs charged to the bowler")
    dot_ball_percentage: float | None
    extras_not_charged: MatchupExtras


class MatchupDismissals(ApiModel):
    credited_to_bowler: int = Field(description="Times the bowler dismissed the batter")
    by_kind: dict[str, int] = Field(
        description="Credited dismissals by kind (bowled, caught, caught and bowled, lbw, "
        "stumped, hit wicket)"
    )
    not_credited: dict[str, int] = Field(
        description="Other dismissals of the batter on these deliveries (e.g. run out). They "
        "are NOT the bowler's wickets and are not in any total above."
    )


class MatchupSample(ApiModel):
    matches: int = Field(description="Matches in which the bowler bowled to the batter")
    innings: int = Field(description="Innings in which the bowler bowled to the batter")
    balls_faced: int
    deliveries: int
    first_match_date: date | None
    last_match_date: date | None
    super_over_deliveries_excluded: int = Field(
        description="Deliveries between the two in super overs (never counted)"
    )


class MatchupInningsOut(ApiModel):
    innings_number: int
    batting: MatchupBatting
    bowling: MatchupBowling
    dismissals: MatchupDismissals


class MatchupMatchOut(ApiModel):
    match_id: str = Field(description="Cricsheet match ID")
    format: str
    start_date: date
    batting_team: TeamRef = Field(description="The batter's team")
    bowling_team: TeamRef = Field(description="The bowler's team")
    venue: VenueRef | None
    batting: MatchupBatting
    bowling: MatchupBowling
    dismissals: MatchupDismissals
    innings: list[MatchupInningsOut]


class MatchupResponse(ApiModel):
    batter: PlayerRef
    bowler: PlayerRef
    batter_photo: PlayerPhoto | None = Field(default=None, description="Verified photo, if any")
    bowler_photo: PlayerPhoto | None = Field(default=None, description="Verified photo, if any")
    filters: AppliedFilters
    stats: MatchupStats = Field(description="Compact summary (kept for compatibility)")
    sample: MatchupSample
    batting: MatchupBatting
    bowling: MatchupBowling
    dismissals: MatchupDismissals
    matches: list[MatchupMatchOut] = Field(description="Every match they met in, newest first")
    notes: list[str]
    coverage: Coverage
    source: DataSource


# --- matches -------------------------------------------------------------------------------------


class MatchListItem(ApiModel):
    id: str = Field(description="Cricsheet match ID")
    format: str
    start_date: date
    end_date: date
    season: str
    event_name: str | None
    event_match_number: int | None
    teams: list[TeamRef]
    venue: VenueRef | None
    city: str | None
    toss_winner: TeamRef | None
    toss_decision: str | None
    winner: TeamRef | None
    result: str = Field(description="Result as stated by the source")


class MatchListResponse(ApiModel):
    filters: dict
    order: str
    items: list[MatchListItem]
    pagination: Pagination
    source: DataSource


class BattingRowOut(ApiModel):
    player: PlayerRef
    position: int
    runs: int
    balls_faced: int
    fours: int
    sixes: int
    strike_rate: float | None
    not_out: bool
    dismissal_kind: str | None
    bowler: PlayerRef | None
    fielders: list[PlayerRef | None]


class BowlingRowOut(ApiModel):
    player: PlayerRef
    overs: str
    legal_balls: int
    maidens: int
    runs_conceded: int
    wickets: int
    wides: int
    noballs: int
    dots: int
    economy: float | None


class FallOfWicketOut(ApiModel):
    wicket_number: int
    player: PlayerRef
    kind: str
    score: int
    over: str


class ExtrasOut(ApiModel):
    wides: int
    noballs: int
    byes: int
    legbyes: int
    penalty: int
    total: int


class InningsScorecardOut(ApiModel):
    innings_number: int
    batting_team: TeamRef
    bowling_team: TeamRef
    is_super_over: bool
    declared: bool
    forfeited: bool
    total: int
    wickets: int
    overs: str
    legal_balls: int
    run_rate: float | None
    extras: ExtrasOut
    penalty_runs_pre: int | None
    penalty_runs_post: int | None
    target_runs: int | None
    target_overs: Decimal | None
    batting: list[BattingRowOut]
    did_not_bat: list[PlayerRef]
    bowling: list[BowlingRowOut]
    fall_of_wickets: list[FallOfWicketOut]


class SquadOut(ApiModel):
    team: TeamRef
    players: list[PlayerRef]


class MatchDetailResponse(MatchListItem):
    outcome_by_runs: int | None
    outcome_by_wickets: int | None
    outcome_by_innings: bool | None
    outcome_method: str | None
    outcome_result: str | None
    data_version: str
    squads: list[SquadOut]
    innings: list[InningsScorecardOut]
    source: DataSource


# --- catalogue -----------------------------------------------------------------------------------


class TeamOut(ApiModel):
    id: int
    name: str
    matches: int
    formats: list[str]


class VenueOut(ApiModel):
    id: int
    name: str
    city: str | None
    cricsheet_id: str | None
    matches: int


class TeamListResponse(ApiModel):
    items: list[TeamOut]
    pagination: Pagination


class VenueListResponse(ApiModel):
    items: list[VenueOut]
    pagination: Pagination


class CoverageResponse(ApiModel):
    coverage: Coverage
    source: DataSource
