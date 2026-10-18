"""Shared query parameters for the v1 API.

- ``strict_query_params``: rejects unknown and repeated query parameters (422). This matters for
  comparisons: a request such as ``format_a=test&format_b=odi`` must fail loudly instead of being
  silently ignored.
- ``StatsQuery``: the shared statistics filter (format, start-date range, opponent, venue,
  innings), converted to the engine's ``StatsFilter``.
- ``PageQuery``: bounded pagination.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Annotated

from fastapi import Depends, Query, Request

from app.core.errors import ApiError
from app.ingest.sources import MatchFormat
from app.services.stats import StatsFilter

MAX_PAGE_SIZE = 100


class FormatName(StrEnum):
    """Accepted ``format`` values (lower case, as in the ingestion CLI)."""

    test = "test"
    odi = "odi"
    t20i = "t20i"
    ipl = "ipl"

    @property
    def engine(self) -> MatchFormat:
        return MatchFormat(self.value.upper())


FORMAT_HELP = "test, odi, t20i or ipl (IPL is never mixed into international statistics)"
FIRST_IPL_SEASON = 2008


class Phase(StrEnum):
    powerplay = "powerplay"
    middle = "middle"
    death = "death"


class Order(StrEnum):
    newest_first = "newest_first"
    oldest_first = "oldest_first"


def _allowed_query_names(dependant) -> set[str]:
    names = {getattr(p, "alias", None) or p.name for p in getattr(dependant, "query_params", [])}
    for sub in getattr(dependant, "dependencies", []):
        names |= _allowed_query_names(sub)
    return names


def strict_query_params(request: Request) -> None:
    route = request.scope.get("route")
    dependant = getattr(route, "dependant", None)
    if dependant is None:  # pragma: no cover - always set for API routes
        return
    allowed = _allowed_query_names(dependant)
    unknown = sorted(k for k in request.query_params if k not in allowed)
    if unknown:
        raise ApiError(
            422,
            "unknown_parameter",
            f"Unknown query parameter(s): {', '.join(unknown)}.",
            [{"loc": ["query", k], "msg": "not a parameter of this endpoint"} for k in unknown],
        )
    repeated = sorted(
        k for k in set(request.query_params) if len(request.query_params.getlist(k)) > 1
    )
    if repeated:
        raise ApiError(
            422,
            "repeated_parameter",
            f"Query parameter(s) given more than once: {', '.join(repeated)}.",
            [{"loc": ["query", k], "msg": "give this parameter once"} for k in repeated],
        )


FromDate = Annotated[
    date | None,
    Query(alias="from", description="Earliest match start date (YYYY-MM-DD), inclusive"),
]
ToDate = Annotated[
    date | None, Query(alias="to", description="Latest match start date (YYYY-MM-DD), inclusive")
]
OpponentId = Annotated[int | None, Query(alias="opponent", ge=1, description="Opponent team ID")]
VenueId = Annotated[int | None, Query(alias="venue", ge=1, description="Venue ID (see /venues)")]
InningsNumber = Annotated[
    int | None, Query(alias="innings", ge=1, le=4, description="Innings of the match (1-4)")
]
Season = Annotated[
    int | None,
    Query(
        ge=FIRST_IPL_SEASON,
        le=2100,
        description="IPL season (the year it was played, e.g. 2020); only with format=ipl",
    ),
]
PlayerTeam = Annotated[
    int | None,
    Query(alias="team", ge=1, description="Only matches the player played for this team (ID)"),
]


def season_dates(season: int) -> tuple[date, date]:
    """An IPL season is the calendar year it was played in. Cricsheet labels three seasons
    "2007/08", "2009/10" and "2020/21", but every IPL season falls within one calendar year."""
    return date(season, 1, 1), date(season, 12, 31)


def check_season(
    format: "FormatName | None", season: int | None, date_from: date | None, date_to: date | None
) -> None:
    if season is None:
        return
    if format is not FormatName.ipl:
        raise ApiError(
            422,
            "season_requires_ipl",
            "'season' is only available with format=ipl.",
            [{"loc": ["query", "season"], "msg": "use format=ipl"}],
        )
    if date_from is not None or date_to is not None:
        raise ApiError(
            422,
            "invalid_filter",
            "Use either 'season' or 'from'/'to', not both.",
            [{"loc": ["query", "season"], "msg": "cannot be combined with from/to"}],
        )


def check_dates(date_from: date | None, date_to: date | None) -> None:
    if date_from is not None and date_to is not None and date_to < date_from:
        raise ApiError(
            422,
            "invalid_date_range",
            "'to' must not be earlier than 'from'.",
            [{"loc": ["query", "to"], "msg": "earlier than 'from'"}],
        )


@dataclass(frozen=True)
class StatsQuery:
    format: FormatName | None
    date_from: date | None
    date_to: date | None
    opponent_id: int | None
    venue_id: int | None
    innings_number: int | None
    season: int | None = None

    @property
    def match_dates(self) -> tuple[date | None, date | None]:
        """The date range applied: the season's year when ``season`` is given."""
        if self.season is not None:
            return season_dates(self.season)
        return self.date_from, self.date_to

    def to_filter(
        self,
        *,
        combine_formats: bool = False,
        team_id: int | None = None,
        player_id: str | None = None,
    ) -> StatsFilter:
        """``combine_formats`` aggregates the three international formats only (never IPL)."""
        if self.format is None and not combine_formats:
            raise ApiError(
                422,
                "format_required",
                "A 'format' (test, odi, t20i or ipl) is required.",
                [{"loc": ["query", "format"], "msg": "required"}],
            )
        date_from, date_to = self.match_dates
        return StatsFilter(
            format=None if combine_formats else self.format.engine,  # type: ignore[union-attr]
            date_from=date_from,
            date_to=date_to,
            opponent_id=self.opponent_id,
            venue_id=self.venue_id,
            innings_number=self.innings_number,
            combine_formats=combine_formats,
            team_id=team_id,
            player_id=player_id if team_id is not None else None,
        )


def stats_query(
    format: Annotated[FormatName | None, Query(description=FORMAT_HELP)] = None,
    date_from: FromDate = None,
    date_to: ToDate = None,
    opponent_id: OpponentId = None,
    venue_id: VenueId = None,
    innings_number: InningsNumber = None,
    season: Season = None,
) -> StatsQuery:
    check_dates(date_from, date_to)
    check_season(format, season, date_from, date_to)
    return StatsQuery(format, date_from, date_to, opponent_id, venue_id, innings_number, season)


@dataclass(frozen=True)
class PageQuery:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def page_query(
    page: Annotated[int, Query(ge=1, le=10_000, description="1-based page number")] = 1,
    page_size: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=f"Items per page (max {MAX_PAGE_SIZE})")
    ] = 20,
) -> PageQuery:
    return PageQuery(page, page_size)


StatsQueryDep = Annotated[StatsQuery, Depends(stats_query)]
PageDep = Annotated[PageQuery, Depends(page_query)]
