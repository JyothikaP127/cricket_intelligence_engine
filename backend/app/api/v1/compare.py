"""Player comparison and batter-v-bowler matchups."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbConnection
from app.api.v1.common import (
    PLAYER_ID_PATTERN,
    InvalidFilter,
    applied_filters,
    coverage,
    player_ref,
    source,
)
from app.api.v1.params import (
    FORMAT_HELP,
    FormatName,
    FromDate,
    InningsNumber,
    Phase,
    StatsQuery,
    StatsQueryDep,
    ToDate,
    VenueId,
    check_dates,
)
from app.core.errors import ApiError
from app.schemas.stats import (
    BattingStats,
    BowlingStats,
    ComparisonResponse,
    ComparisonSideOut,
    FieldingStats,
    MatchupResponse,
    MatchupStats,
    Sample,
    TeamRecordStats,
)
from app.services.photos import photo_for
from app.services.stats import StatsFilter, StatsService

router = APIRouter(tags=["comparison"])

PlayerParam = Annotated[str, Query(pattern=PLAYER_ID_PATTERN, description="Cricsheet person ID")]
SMALL_SAMPLE = 5

COMPARE_DESCRIPTION = """
Compare two players **under one shared set of filters**.

The filter parameters (`format`, `from`, `to`, `opponent`, `venue`, `innings`, `phase`) are given
once and applied identically to both players; there are no per-player filters, and unknown or
repeated parameters (e.g. `format_a`, or `format` twice) are rejected with 422. The applied
filters are echoed in `filters`. A single format is required (no cross-format comparisons).

Each side reports its `sample` (matches and innings that qualified) so that differences in
sample size are visible. A player with no qualifying data gets zero counts and `null` rates.
"""


@router.get(
    "/compare",
    response_model=ComparisonResponse,
    summary="Compare two players",
    description=COMPARE_DESCRIPTION,
)
def compare(
    conn: DbConnection,
    player_a: PlayerParam,
    player_b: PlayerParam,
    query: StatsQueryDep,
    phase: Annotated[Phase | None, Query(description="ODI/T20I/IPL phase applied to both")] = None,
) -> ComparisonResponse:
    return run_comparison(conn, player_a, player_b, query, phase)


def run_comparison(
    conn, player_a: str, player_b: str, query: StatsQuery, phase: Phase | None
) -> ComparisonResponse:
    """Shared by GET /compare and saved comparisons: one filter set for both players."""
    if query.format is None:
        raise ApiError(
            422,
            "format_required",
            "A single 'format' (test, odi, t20i or ipl) is required for comparisons.",
            [{"loc": ["query", "format"], "msg": "required"}],
        )
    if player_a == player_b:
        raise ApiError(422, "same_player", "Choose two different players to compare.")
    if phase is not None and query.format == FormatName.test:
        raise ApiError(
            422, "phase_not_available", "Phase comparisons are only defined for odi, t20i and ipl."
        )
    refs = [player_ref(conn, player_a), player_ref(conn, player_b)]
    filters = applied_filters(
        conn,
        format=query.format.value,
        date_from=query.match_dates[0],
        date_to=query.match_dates[1],
        opponent_id=query.opponent_id,
        venue_id=query.venue_id,
        innings=query.innings_number,
        phase=phase.value if phase else None,
        season=query.season,
    )
    shared: StatsFilter = query.to_filter()  # ONE filter object used for both players
    try:
        result = StatsService(conn).compare(
            (player_a, player_b), shared, phase.value if phase else None
        )
    except ValueError as exc:
        raise InvalidFilter(str(exc)) from None

    sides = [
        ComparisonSideOut(
            player=ref,
            photo=photo_for(ref.id),
            sample=Sample(
                matches=s.matches,
                batting_innings=s.batting_innings,
                bowling_innings=s.bowling_innings,
                first_match_date=s.first_match_date,
                last_match_date=s.last_match_date,
            ),
            batting=BattingStats.model_validate(s.batting),
            bowling=BowlingStats.model_validate(s.bowling),
            fielding=FieldingStats.model_validate(s.fielding) if s.fielding else None,
            team_record=TeamRecordStats.model_validate(s.team_record),
        )
        for ref, s in zip(refs, result.sides, strict=True)
    ]
    notes = []
    for side in sides:
        if side.sample.matches == 0:
            notes.append(f"{side.player.name} has no matches matching these filters.")
        elif (
            side.sample.batting_innings < SMALL_SAMPLE
            and side.sample.bowling_innings < SMALL_SAMPLE
        ):
            notes.append(
                f"{side.player.name} has a small sample "
                f"({side.sample.batting_innings} batting / "
                f"{side.sample.bowling_innings} bowling innings)."
            )
    if phase is not None:
        notes.append("Fielding is not phase-specific and is omitted for phase comparisons.")
    return ComparisonResponse(
        filters=filters, players=sides, notes=notes, coverage=coverage(conn), source=source()
    )


@router.get("/matchups", response_model=MatchupResponse, summary="Batter v bowler")
def matchup(
    conn: DbConnection,
    batter: PlayerParam,
    bowler: PlayerParam,
    format: Annotated[FormatName, Query(description=FORMAT_HELP)],
    date_from: FromDate = None,
    date_to: ToDate = None,
    venue_id: VenueId = None,
    innings_number: InningsNumber = None,
) -> MatchupResponse:
    """Every delivery from `bowler` to `batter` in one format (regular innings). Dismissals
    count only when credited to the bowler (a run out off their delivery does not)."""
    check_dates(date_from, date_to)
    if batter == bowler:
        raise ApiError(422, "same_player", "Batter and bowler must be different players.")
    refs = player_ref(conn, batter), player_ref(conn, bowler)
    filters = applied_filters(
        conn,
        format=format.value,
        date_from=date_from,
        date_to=date_to,
        venue_id=venue_id,
        innings=innings_number,
    )
    flt = StatsFilter(
        format=format.engine,
        date_from=date_from,
        date_to=date_to,
        venue_id=venue_id,
        innings_number=innings_number,
    )
    m = StatsService(conn).matchup(batter, bowler, flt)
    return MatchupResponse(
        batter=refs[0],
        bowler=refs[1],
        filters=filters,
        stats=MatchupStats.model_validate(m),
        coverage=coverage(conn),
        source=source(),
    )
