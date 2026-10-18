"""Player endpoints: search, profile, statistics, match history, recent form, splits."""

from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import DbConnection
from app.api.v1.common import (
    PLAYER_ID_PATTERN,
    InvalidFilter,
    api_format,
    applied_filters,
    coverage,
    pagination,
    performances_out,
    player_ref,
    source,
)
from app.api.v1.params import (
    FORMAT_HELP,
    FormatName,
    FromDate,
    OpponentId,
    Order,
    PageDep,
    PlayerTeam,
    StatsQueryDep,
    ToDate,
    VenueId,
    check_dates,
)
from app.core.errors import ApiError
from app.schemas.stats import (
    BattingStats,
    BowlingStats,
    FieldingStats,
    FormatStats,
    MatchHistoryResponse,
    PlayerProfileResponse,
    PlayerSearchResponse,
    PlayerSearchResult,
    PlayerStatsResponse,
    RecentFormResponse,
    Sample,
    SplitRowOut,
    SplitsResponse,
    TeamRecordStats,
)
from app.services import catalog
from app.services.photos import photo_for
from app.services.stats import StatsService

router = APIRouter(prefix="/players", tags=["players"])

PlayerId = Annotated[
    str,
    Path(
        pattern=PLAYER_ID_PATTERN,
        description="Cricsheet person ID (8 lower-case hex digits)",
        examples=["ba607b88"],
    ),
]


class SplitBy(StrEnum):
    opponent = "opponent"
    venue = "venue"
    innings = "innings"
    year = "year"
    phase = "phase"


def _format_stats(stats) -> FormatStats:
    return FormatStats(
        format="all" if stats.filter["combined"] else api_format(stats.filter["formats"][0]),
        sample=Sample(
            matches=stats.matches,
            batting_innings=stats.batting.innings,
            bowling_innings=stats.bowling.innings,
            first_match_date=stats.first_match_date,
            last_match_date=stats.last_match_date,
        ),
        batting=BattingStats.model_validate(stats.batting),
        bowling=BowlingStats.model_validate(stats.bowling),
        fielding=FieldingStats.model_validate(stats.fielding),
        team_record=TeamRecordStats.model_validate(stats.team_record),
    )


@router.get("", response_model=PlayerSearchResponse, summary="Search players")
def search_players(
    conn: DbConnection,
    page: PageDep,
    q: Annotated[
        str,
        Query(
            min_length=2,
            max_length=100,
            description="Name, alias (e.g. 'Virat Kohli'), Cricsheet ID or "
            "external ID (e.g. Cricinfo '253802')",
        ),
    ],
    played_only: Annotated[bool, Query(description="Only people with imported matches")] = True,
) -> PlayerSearchResponse:
    """Case-insensitive search. Exact matches rank first, then prefixes, then substrings; ties
    by number of imported matches. Names are not unique: always use the returned `id`."""
    if not q.strip() or len(q.strip()) < 2:
        raise ApiError(422, "invalid_query", "Search text must have at least 2 characters.")
    hits, total = catalog.search_players(
        conn, q, limit=page.page_size, offset=page.offset, played_only=played_only
    )
    return PlayerSearchResponse(
        query=q.strip(),
        items=[
            PlayerSearchResult(
                **{**h.__dict__, "formats": [api_format(f) for f in h.formats]},
                photo=photo_for(h.id),
            )
            for h in hits
        ],
        pagination=pagination(page.page, page.page_size, total),
        source=source(),
    )


@router.get("/{player_id}", response_model=PlayerProfileResponse, summary="Player profile")
def get_player(conn: DbConnection, player_id: PlayerId) -> PlayerProfileResponse:
    profile = catalog.player_profile(conn, player_id)
    if profile is None:
        player_ref(conn, player_id)  # raises 404
    formats = [
        {
            **f.__dict__,
            "format": api_format(f.format),
            "team_refs": [{"id": tid, "name": name} for tid, name in f.team_refs],
        }
        for f in profile.formats
    ]
    return PlayerProfileResponse(
        **{**profile.__dict__, "formats": formats},
        photo=photo_for(profile.id),
        coverage=coverage(conn),
        source=source(),
    )


@router.get("/{player_id}/stats", response_model=PlayerStatsResponse, summary="Player statistics")
def player_stats(
    conn: DbConnection,
    player_id: PlayerId,
    query: StatsQueryDep,
    team: PlayerTeam = None,
    combined: Annotated[
        bool,
        Query(
            description="Explicitly aggregate the three international formats (Test, ODI, "
            "T20I; never IPL). Cannot be used with 'format'."
        ),
    ] = False,
) -> PlayerStatsResponse:
    """Batting, bowling and fielding. With `format`, one result; without it, one result per
    **international** format (Test, ODI, T20I; formats are never mixed). IPL statistics are
    returned only with `format=ipl`. `combined=true` returns one explicit international total
    (IPL excluded). `opponent` gives the head-to-head record against that team; `team` keeps
    only matches the player played for that team (e.g. one IPL franchise)."""
    if combined and query.format is not None:
        raise ApiError(422, "invalid_filter", "Use either 'format' or 'combined=true', not both.")
    if team is not None and query.format is None:
        raise ApiError(
            422,
            "format_required",
            "'team' needs a single 'format'.",
            [{"loc": ["query", "format"], "msg": "required with 'team'"}],
        )
    player = player_ref(conn, player_id)
    label = "all" if combined else (query.format.value if query.format else "all")
    date_from, date_to = query.match_dates
    filters = applied_filters(
        conn,
        format=label,
        combined=combined,
        date_from=date_from,
        date_to=date_to,
        opponent_id=query.opponent_id,
        venue_id=query.venue_id,
        innings=query.innings_number,
        season=query.season,
        team_id=team,
    )
    service = StatsService(conn)
    if combined or query.format is not None:
        flt = query.to_filter(combine_formats=combined, team_id=team, player_id=player_id)
        results = [service.player_stats(player_id, flt)]
    else:
        results = list(
            service.player_stats_by_format(
                player_id,
                date_from=query.date_from,
                date_to=query.date_to,
                opponent_id=query.opponent_id,
                venue_id=query.venue_id,
                innings_number=query.innings_number,
            ).values()
        )
    return PlayerStatsResponse(
        player=player,
        filters=filters,
        results=[_format_stats(r) for r in results],
        coverage=coverage(conn),
        source=source(),
    )


@router.get(
    "/{player_id}/matches", response_model=MatchHistoryResponse, summary="Player match history"
)
def match_history(
    conn: DbConnection,
    player_id: PlayerId,
    query: StatsQueryDep,
    page: PageDep,
    team: PlayerTeam = None,
    order: Order = Order.newest_first,
) -> MatchHistoryResponse:
    """Every match the player was listed in (paged), with their innings in it. Without
    `format` the three international formats are listed (each item states its format;
    nothing is aggregated); IPL matches are listed with `format=ipl`."""
    if team is not None and query.format is None:
        raise ApiError(
            422,
            "format_required",
            "'team' needs a single 'format'.",
            [{"loc": ["query", "format"], "msg": "required with 'team'"}],
        )
    player = player_ref(conn, player_id)
    date_from, date_to = query.match_dates
    filters = applied_filters(
        conn,
        format=query.format.value if query.format else "all",
        date_from=date_from,
        date_to=date_to,
        opponent_id=query.opponent_id,
        venue_id=query.venue_id,
        innings=query.innings_number,
        season=query.season,
        team_id=team,
    )
    flt = query.to_filter(combine_formats=query.format is None, team_id=team, player_id=player_id)
    items, total = StatsService(conn).match_history(
        player_id,
        flt,
        limit=page.page_size,
        offset=page.offset,
        newest_first=order == Order.newest_first,
    )
    return MatchHistoryResponse(
        player=player,
        filters=filters,
        order=order.value,
        items=performances_out(conn, items),
        pagination=pagination(page.page, page.page_size, total),
        coverage=coverage(conn),
        source=source(),
    )


@router.get("/{player_id}/form", response_model=RecentFormResponse, summary="Recent form")
def recent_form(
    conn: DbConnection,
    player_id: PlayerId,
    format: Annotated[FormatName, Query(description=FORMAT_HELP)],
    limit: Annotated[int, Query(ge=1, le=50, description="Number of most recent matches")] = 10,
    date_from: FromDate = None,
    date_to: ToDate = None,
    opponent_id: OpponentId = None,
    venue_id: VenueId = None,
) -> RecentFormResponse:
    """The player's last `limit` matches in one format, returned **oldest first**."""
    check_dates(date_from, date_to)
    player = player_ref(conn, player_id)
    filters = applied_filters(
        conn,
        format=format.value,
        date_from=date_from,
        date_to=date_to,
        opponent_id=opponent_id,
        venue_id=venue_id,
    )
    items = StatsService(conn).recent_form(
        player_id,
        format.engine,
        limit,
        date_from=date_from,
        date_to=date_to,
        opponent_id=opponent_id,
        venue_id=venue_id,
    )
    return RecentFormResponse(
        player=player,
        filters=filters,
        limit=limit,
        items=performances_out(conn, items),
        coverage=coverage(conn),
        source=source(),
    )


@router.get("/{player_id}/splits/{by}", response_model=SplitsResponse, summary="Player splits")
def player_splits(
    conn: DbConnection,
    player_id: PlayerId,
    by: SplitBy,
    query: StatsQueryDep,
    team: PlayerTeam = None,
) -> SplitsResponse:
    """Batting and bowling grouped by `opponent`, `venue`, `innings`, `year` or `phase` for
    one format. Phases: ODI 1-10/11-40/41-50, T20I and IPL 1-6/7-15/16-20 (over numbers); not
    available for Tests (`available: false`)."""
    player = player_ref(conn, player_id)
    flt = query.to_filter(team_id=team, player_id=player_id)
    date_from, date_to = query.match_dates
    filters = applied_filters(
        conn,
        format=query.format.value,  # type: ignore[union-attr]  # to_filter requires a format
        date_from=date_from,
        date_to=date_to,
        opponent_id=query.opponent_id,
        venue_id=query.venue_id,
        innings=query.innings_number,
        season=query.season,
        team_id=team,
    )
    engine_by = "innings_number" if by == SplitBy.innings else by.value
    try:
        result = StatsService(conn).splits(player_id, flt, engine_by)
    except ValueError as exc:  # pragma: no cover - by is validated by the enum
        raise InvalidFilter(str(exc)) from None
    labels: dict = {}
    if by == SplitBy.opponent:
        labels = catalog.team_names(conn, {r.key for r in result.rows})
    elif by == SplitBy.venue:
        venues = catalog.venue_names(conn, {r.key for r in result.rows})
        labels = {
            k: f"{v['name']}, {v['city']}" if v["city"] else v["name"] for k, v in venues.items()
        }
    elif by == SplitBy.phase:
        labels = {r.key: str(r.key) for r in result.rows}
    rows = [
        SplitRowOut(
            key=r.key,
            label=labels.get(r.key, None if r.key is None else str(r.key)),
            batting=BattingStats.model_validate(r.batting),
            bowling=BowlingStats.model_validate(r.bowling),
        )
        for r in result.rows
    ]
    return SplitsResponse(
        player=player,
        by=by.value,
        filters=filters,
        available=result.available,
        note=result.note,
        rows=rows,
        coverage=coverage(conn),
        source=source(),
    )
