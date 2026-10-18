"""Helpers shared by the v1 routers: coverage, attribution, pagination, filter echo, and
conversion of statistics-engine results into response models."""

import math

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Connection

from app.api.v1.meta import CRICSHEET
from app.core.errors import ApiError, error_response
from app.ingest.report import COVERAGE_NOTES
from app.schemas.meta import DataSource
from app.schemas.stats import (
    AppliedFilters,
    BattingRowOut,
    BowlingRowOut,
    Coverage,
    ExtrasOut,
    FallOfWicketOut,
    FormatCoverage,
    InningsBatting,
    InningsBowling,
    InningsScorecardOut,
    MatchPerformanceOut,
    Pagination,
    PlayerRef,
    TeamRef,
    VenueRef,
)
from app.services import catalog
from app.services.stats import MatchNotFound, PlayerNotFound
from app.services.stats import repository as repo
from app.services.stats.models import MatchPerformance
from app.services.stats.rules import format_overs, ratio
from app.services.stats.scorecard import InningsScorecard

PLAYER_ID_PATTERN = r"^[0-9a-f]{8}$"


def api_format(value: str) -> str:
    """Engine format ('ODI') -> API format ('odi')."""
    return value.lower()


def source() -> DataSource:
    return CRICSHEET


FORMAT_NAMES = {"test": "Tests", "odi": "ODIs", "t20i": "T20Is", "ipl": "IPL"}


def coverage(conn: Connection) -> Coverage:
    dataset = [
        FormatCoverage(**{**row, "format": api_format(row["format"])})
        for row in catalog.dataset_coverage(conn)
    ]
    requested_from = catalog.import_target_from(conn)
    spans = [
        f"{FORMAT_NAMES.get(d.format, d.format)} {d.first_match_date} to {d.last_match_date}"
        for d in dataset
        if d.first_match_date
    ]
    notes = [
        "Statistics are computed only from the imported Cricsheet matches ("
        + ("; ".join(spans) if spans else "no matches imported")
        + "); they are not complete career records."
    ]
    if requested_from:
        # The IPL began in 2008, so its later start is not a gap (noted separately below).
        later = [
            d
            for d in dataset
            if d.format != "ipl" and d.first_match_date and d.first_match_date > requested_from
        ]
        if later:
            notes.append(
                f"Matches were requested from {requested_from} onward, but the earliest "
                "imported match is later for "
                + ", ".join(
                    f"{FORMAT_NAMES.get(d.format, d.format)} ({d.first_match_date})" for d in later
                )
                + ": Cricsheet provides no earlier ball-by-ball data for those formats. Coverage "
                "after those dates is also incomplete (some matches have no data file)."
            )
    ipl = next((d for d in dataset if d.format == "ipl" and d.first_match_date), None)
    if ipl is not None:
        notes.append(
            f"IPL: {ipl.matches} matches from the first season (2008) to {ipl.last_match_date}. "
            "IPL statistics are always separate from international statistics: 'all formats' "
            "means Test, ODI and T20I, never IPL. Seasons are named by the year they were "
            "played, and franchise names are shown as recorded (renamed franchises are not "
            "merged)."
        )
    notes.extend(COVERAGE_NOTES)
    return Coverage(dataset=dataset, requested_from=requested_from, notes=notes)


def pagination(page: int, page_size: int, total: int) -> Pagination:
    pages = math.ceil(total / page_size) if total else 0
    return Pagination(
        page=page, page_size=page_size, total=total, total_pages=pages, has_next=page < pages
    )


def player_ref(conn: Connection, player_id: str) -> PlayerRef:
    person = repo.get_person(conn, player_id)
    if person is None:
        raise PlayerNotFound(player_id)
    return PlayerRef(id=person.id, name=person.unique_name or person.name)


def applied_filters(
    conn: Connection,
    *,
    format: str,
    combined: bool = False,
    date_from=None,
    date_to=None,
    opponent_id: int | None = None,
    venue_id: int | None = None,
    innings: int | None = None,
    phase: str | None = None,
    season: int | None = None,
    team_id: int | None = None,
) -> AppliedFilters:
    """Echo of the effective filters. Unknown team/venue IDs are rejected (422)."""
    opponent = venue = team = None
    if team_id is not None:
        names = catalog.team_names(conn, {team_id})
        if team_id not in names:
            raise ApiError(
                422,
                "unknown_team",
                f"No team with ID {team_id}.",
                [{"loc": ["query", "team"], "msg": "unknown team ID"}],
            )
        team = TeamRef(id=team_id, name=names[team_id])
    if opponent_id is not None:
        names = catalog.team_names(conn, {opponent_id})
        if opponent_id not in names:
            raise ApiError(
                422,
                "unknown_team",
                f"No team with ID {opponent_id}.",
                [{"loc": ["query", "opponent"], "msg": "unknown team ID"}],
            )
        opponent = TeamRef(id=opponent_id, name=names[opponent_id])
    if venue_id is not None:
        found = catalog.venue_names(conn, {venue_id})
        if venue_id not in found:
            raise ApiError(
                422,
                "unknown_venue",
                f"No venue with ID {venue_id}.",
                [{"loc": ["query", "venue"], "msg": "unknown venue ID"}],
            )
        venue = VenueRef(**found[venue_id])
    return AppliedFilters(
        format=format,
        combined=combined,
        date_from=date_from,
        date_to=date_to,
        season=season,
        team=team,
        opponent=opponent,
        venue=venue,
        innings=innings,
        phase=phase,
    )


# --- conversions ---------------------------------------------------------------------------------


def performances_out(conn: Connection, items: list[MatchPerformance]) -> list[MatchPerformanceOut]:
    """Convert match performances; names/venues/match IDs are fetched in three batch queries."""
    if not items:
        return []
    teams = catalog.team_names(conn, {i.team_id for i in items} | {i.opponent_id for i in items})
    venues = catalog.venue_names(conn, {i.venue_id for i in items})
    source_ids = repo.source_match_ids(conn, [i.match_id for i in items])
    out = []
    for p in items:
        out.append(
            MatchPerformanceOut(
                match_id=source_ids[p.match_id],
                format=api_format(p.format),
                start_date=p.start_date,
                team=TeamRef(id=p.team_id, name=teams.get(p.team_id, "")),
                opponent=TeamRef(id=p.opponent_id, name=teams.get(p.opponent_id, "")),
                venue=VenueRef(**venues[p.venue_id]) if p.venue_id in venues else None,
                team_result=p.team_result,
                did_not_bat=not p.batting,
                did_not_bowl=not p.bowling,
                batting=[
                    InningsBatting(
                        innings_number=b.innings.innings_number,
                        runs=b.runs,
                        balls_faced=b.balls_faced,
                        fours=b.fours,
                        sixes=b.sixes,
                        not_out=b.not_out,
                        dismissal_kind=b.dismissal_kind,
                        strike_rate=ratio(b.runs, b.balls_faced, 100),
                    )
                    for b in p.batting
                ],
                bowling=[
                    InningsBowling(
                        innings_number=b.innings.innings_number,
                        overs=format_overs(b.legal_balls, b.innings.balls_per_over),
                        legal_balls=b.legal_balls,
                        maidens=b.maidens,
                        runs_conceded=b.runs_conceded,
                        wickets=b.wickets,
                        wides=b.wides,
                        noballs=b.noballs,
                        economy=ratio(b.runs_conceded, b.legal_balls, b.innings.balls_per_over),
                    )
                    for b in p.bowling
                ],
            )
        )
    return out


def scorecard_out(
    card: InningsScorecard, names: dict[str, str], teams: dict[int, str]
) -> InningsScorecardOut:
    def ref(pid: str | None) -> PlayerRef | None:
        return None if pid is None else PlayerRef(id=pid, name=names.get(pid, pid))

    return InningsScorecardOut(
        innings_number=card.innings_number,
        batting_team=TeamRef(id=card.batting_team_id, name=teams.get(card.batting_team_id, "")),
        bowling_team=TeamRef(id=card.bowling_team_id, name=teams.get(card.bowling_team_id, "")),
        is_super_over=card.is_super_over,
        declared=card.declared,
        forfeited=card.forfeited,
        total=card.total,
        wickets=card.wickets,
        overs=card.overs,
        legal_balls=card.legal_balls,
        run_rate=card.run_rate,
        extras=ExtrasOut(**card.extras.to_dict(), total=card.extras_total),
        penalty_runs_pre=card.penalty_runs_pre,
        penalty_runs_post=card.penalty_runs_post,
        target_runs=card.target_runs,
        target_overs=card.target_overs,
        batting=[
            BattingRowOut(
                player=ref(r.player_id),
                position=r.position,
                runs=r.runs,
                balls_faced=r.balls_faced,
                fours=r.fours,
                sixes=r.sixes,
                strike_rate=r.strike_rate,
                not_out=r.not_out,
                dismissal_kind=r.dismissal_kind,
                bowler=ref(r.bowler_id),
                fielders=[ref(f) for f in r.fielder_ids],
            )
            for r in card.batting
        ],
        did_not_bat=[ref(p) for p in card.did_not_bat],
        bowling=[
            BowlingRowOut(
                player=ref(r.player_id),
                **{k: v for k, v in r.to_dict().items() if k != "player_id"},
            )
            for r in card.bowling
        ],
        fall_of_wickets=[
            FallOfWicketOut(
                wicket_number=f.wicket_number,
                player=ref(f.player_out_id),
                kind=f.kind,
                score=f.score,
                over=f.over,
            )
            for f in card.fall_of_wickets
        ],
    )


# --- error mapping -------------------------------------------------------------------------------


async def _player_not_found(request: Request, exc: PlayerNotFound) -> JSONResponse:
    return error_response(request, 404, "player_not_found", f"No player with ID {exc.args[0]}.")


async def _match_not_found(request: Request, exc: MatchNotFound) -> JSONResponse:
    return error_response(request, 404, "match_not_found", f"No match with ID {exc.args[0]}.")


async def _invalid_filter(request: Request, exc: ValueError) -> JSONResponse:
    return error_response(request, 422, "invalid_filter", str(exc))


class InvalidFilter(ValueError):
    """Raised by the API layer for filter combinations the engine rejects."""


def register_stats_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(PlayerNotFound, _player_not_found)
    app.add_exception_handler(MatchNotFound, _match_not_found)
    app.add_exception_handler(InvalidFilter, _invalid_filter)
