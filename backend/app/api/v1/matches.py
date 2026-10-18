"""Match search, match details (with scorecards), teams, venues and dataset coverage."""

import re
from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import DbConnection
from app.api.v1.common import api_format, coverage, pagination, scorecard_out, source
from app.api.v1.params import (
    FIRST_IPL_SEASON,
    FormatName,
    FromDate,
    Order,
    PageDep,
    ToDate,
    VenueId,
    check_dates,
    check_season,
    season_dates,
)
from app.core.errors import ApiError
from app.ingest.sources import INTERNATIONAL_FORMATS
from app.schemas.stats import (
    CoverageResponse,
    MatchDetailResponse,
    MatchListItem,
    MatchListResponse,
    PlayerRef,
    SquadOut,
    TeamListResponse,
    TeamOut,
    TeamRef,
    VenueListResponse,
    VenueOut,
    VenueRef,
)
from app.services import catalog
from app.services.stats import MatchNotFound, StatsService
from app.services.stats import repository as repo

router = APIRouter(tags=["matches"])

MatchId = Annotated[
    str, Path(pattern=r"^[0-9]{1,12}$", description="Cricsheet match ID", examples=["1384429"])
]


def _list_item(m) -> MatchListItem:
    names = {m.team1_id: m.team1_name, m.team2_id: m.team2_name}
    team = lambda tid: TeamRef(id=tid, name=names[tid]) if tid in names else None  # noqa: E731
    return MatchListItem(
        id=m.source_match_id,
        format=api_format(m.format),
        start_date=m.start_date,
        end_date=m.end_date,
        season=catalog.season_label(m.format, m.season, m.start_date),
        event_name=m.event_name,
        event_match_number=m.event_match_number,
        teams=[team(m.team1_id), team(m.team2_id)],
        venue=VenueRef(id=m.venue_id, name=m.venue_label, city=m.venue_city)
        if m.venue_id is not None
        else None,
        city=m.city,
        toss_winner=team(m.toss_winner_id),
        toss_decision=m.toss_decision,
        winner=team(m.outcome_winner_id),
        result=catalog.result_text(m, names),
    )


@router.get("/matches", response_model=MatchListResponse, summary="Search and list matches")
def list_matches(
    conn: DbConnection,
    page: PageDep,
    format: Annotated[
        FormatName | None,
        Query(description="test, odi, t20i or ipl; omitted = the three international formats"),
    ] = None,
    date_from: FromDate = None,
    date_to: ToDate = None,
    team: Annotated[int | None, Query(ge=1, description="Team ID (either side)")] = None,
    venue_id: VenueId = None,
    season: Annotated[
        str | None,
        Query(
            max_length=16,
            description="e.g. 2024 or 2023/24 (Cricsheet label); with format=ipl the year the "
            "season was played, e.g. 2020",
        ),
    ] = None,
    order: Order = Order.newest_first,
) -> MatchListResponse:
    """Matches ordered by start date (then ID, so paging is stable). Without `format` only
    international matches are listed; IPL matches are listed with `format=ipl`."""
    check_dates(date_from, date_to)
    formats = [format.engine.value] if format else [str(f) for f in INTERNATIONAL_FORMATS]
    raw_season: str | None = season
    if format is FormatName.ipl and season is not None:
        if not re.fullmatch(r"\d{4}", season) or int(season) < FIRST_IPL_SEASON:
            raise ApiError(
                422,
                "invalid_season",
                "With format=ipl, 'season' is the year it was played (e.g. 2020).",
                [{"loc": ["query", "season"], "msg": "expected a year from 2008"}],
            )
        check_season(format, int(season), date_from, date_to)
        date_from, date_to = season_dates(int(season))
        raw_season = None  # IPL seasons are matched by year, not by Cricsheet's label
    flt = catalog.MatchFilter(
        formats=formats,
        date_from=date_from,
        date_to=date_to,
        team_id=team,
        venue_id=venue_id,
        season=raw_season,
        newest_first=order == Order.newest_first,
    )
    rows, total = catalog.match_rows(conn, flt, limit=page.page_size, offset=page.offset)
    return MatchListResponse(
        filters={
            "format": format.value if format else "all",
            "from": date_from,
            "to": date_to,
            "team": team,
            "venue": venue_id,
            "season": season,
        },
        order=order.value,
        items=[_list_item(m) for m in rows],
        pagination=pagination(page.page, page.page_size, total),
        source=source(),
    )


@router.get(
    "/matches/{match_id}",
    response_model=MatchDetailResponse,
    summary="Match details and scorecards",
)
def get_match(conn: DbConnection, match_id: MatchId) -> MatchDetailResponse:
    """Match metadata, squads and full scorecards for every innings (super overs flagged).
    Scorecards come from the same engine as player statistics."""
    m = catalog.match_by_source_id(conn, match_id)
    if m is None:
        raise MatchNotFound(match_id)
    summary = StatsService(conn).match_summary(m.id)
    squads = repo.match_squads(conn, [m.id])
    people = {p for players in squads.values() for p in players} | set(summary.names)
    names = repo.names_for(conn, people)
    team_names = {m.team1_id: m.team1_name, m.team2_id: m.team2_name}
    item = _list_item(m)
    return MatchDetailResponse(
        **item.model_dump(),
        outcome_by_runs=m.outcome_by_runs,
        outcome_by_wickets=m.outcome_by_wickets,
        outcome_by_innings=m.outcome_by_innings,
        outcome_method=m.outcome_method,
        outcome_result=m.outcome_result,
        data_version=m.data_version,
        squads=[
            SquadOut(
                team=TeamRef(id=tid, name=team_names[tid]),
                players=[
                    PlayerRef(id=p, name=names.get(p, p)) for p in squads.get((m.id, tid), [])
                ],
            )
            for tid in (m.team1_id, m.team2_id)
        ],
        innings=[scorecard_out(card, names, team_names) for card in summary.innings],
        source=source(),
    )


@router.get("/teams", response_model=TeamListResponse, summary="Teams (IDs for filters)")
def list_teams(
    conn: DbConnection,
    page: PageDep,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    format: Annotated[
        FormatName | None, Query(description="Only teams with matches in this format")
    ] = None,
) -> TeamListResponse:
    items, total = catalog.teams(
        conn,
        q,
        limit=page.page_size,
        offset=page.offset,
        fmt=format.engine.value if format else None,
    )
    return TeamListResponse(
        items=[TeamOut(**{**i, "formats": [api_format(f) for f in i["formats"]]}) for i in items],
        pagination=pagination(page.page, page.page_size, total),
    )


@router.get("/venues", response_model=VenueListResponse, summary="Venues (IDs for filters)")
def list_venues(
    conn: DbConnection,
    page: PageDep,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
) -> VenueListResponse:
    items, total = catalog.venues(conn, q, limit=page.page_size, offset=page.offset)
    return VenueListResponse(
        items=[VenueOut(**i) for i in items],
        pagination=pagination(page.page, page.page_size, total),
    )


@router.get("/coverage", response_model=CoverageResponse, summary="Dataset coverage")
def get_coverage(conn: DbConnection) -> CoverageResponse:
    """Imported matches per format with first/last start dates, known gaps, and attribution."""
    return CoverageResponse(coverage=coverage(conn), source=source())
