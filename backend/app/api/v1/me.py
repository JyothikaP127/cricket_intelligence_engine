"""The current user's favourites, saved comparisons, password and account deletion.

Identity always comes from the session cookie, never from the request. Every query filters by
the current user's ID, and records owned by other users answer 404 (not 403), so IDs of other
users' records are not confirmed.
"""

from typing import Annotated

from fastapi import APIRouter, Path, Response
from sqlalchemy import Connection, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import DbConnection, SettingsDep
from app.api.v1.common import PLAYER_ID_PATTERN, applied_filters, pagination, player_ref
from app.api.v1.compare import run_comparison
from app.api.v1.params import FormatName, PageDep, Phase, StatsQuery
from app.auth import service
from app.auth.http import CurrentUserDep, clear_session_cookies
from app.core.errors import ApiError
from app.models import FavoritePlayer, Match, MatchPlayer, Person, SavedComparison
from app.schemas.account import (
    ChangePasswordRequest,
    ChangePasswordResult,
    ComparisonConfig,
    ComparisonPatch,
    DeleteAccountRequest,
    FavoriteListResponse,
    FavoriteOut,
    FavoriteResult,
    SavedComparisonList,
    SavedComparisonOut,
    SavedComparisonResult,
)
from app.schemas.errors import ErrorResponse
from app.schemas.stats import PlayerRef
from app.services.catalog import format_rank
from app.services.photos import photo_for

router = APIRouter(
    prefix="/me",
    tags=["account"],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)

MAX_SAVED_COMPARISONS = 200
PlayerId = Annotated[str, Path(pattern=PLAYER_ID_PATTERN, description="Cricsheet person ID")]
ComparisonId = Annotated[int, Path(ge=1, le=2**62)]


# --- favourites ----------------------------------------------------------------------------------


@router.get("/favorites", response_model=FavoriteListResponse, summary="My favourite players")
def list_favorites(current: CurrentUserDep, conn: DbConnection) -> FavoriteListResponse:
    appearances = (
        select(
            MatchPlayer.person_id,
            func.count(func.distinct(Match.id)).label("matches"),
            func.max(Match.start_date).label("last"),
            func.array_agg(func.distinct(Match.format)).label("formats"),
        )
        .join(Match, Match.id == MatchPlayer.match_id)
        .group_by(MatchPlayer.person_id)
        .subquery()
    )
    rows = conn.execute(
        select(
            Person.id,
            Person.name,
            Person.unique_name,
            FavoritePlayer.created_at,
            appearances.c.matches,
            appearances.c.last,
            appearances.c.formats,
        )
        .join(FavoritePlayer, FavoritePlayer.person_id == Person.id)
        .join(appearances, appearances.c.person_id == Person.id, isouter=True)
        .where(FavoritePlayer.user_id == current.user.id)
        .order_by(FavoritePlayer.created_at.desc(), Person.id)
    ).all()
    items = [
        FavoriteOut(
            player=PlayerRef(id=r.id, name=r.unique_name or r.name),
            photo=photo_for(r.id),
            formats=[
                f.lower() for f in sorted((f for f in (r.formats or []) if f), key=format_rank)
            ],
            matches=r.matches or 0,
            last_match_date=r.last,
            added_at=r.created_at,
        )
        for r in rows
    ]
    return FavoriteListResponse(items=items, total=len(items))


@router.put(
    "/favorites/{player_id}",
    response_model=FavoriteResult,
    responses={201: {"model": FavoriteResult}, 404: {"model": ErrorResponse}},
    summary="Add a favourite (idempotent)",
)
def add_favorite(
    player_id: PlayerId, current: CurrentUserDep, conn: DbConnection, response: Response
) -> FavoriteResult:
    """201 when added, 200 when it was already a favourite. 404 for unknown players."""
    ref = player_ref(conn, player_id)  # 404 player_not_found
    created = (
        conn.execute(
            pg_insert(FavoritePlayer)
            .values(user_id=current.user.id, person_id=player_id)
            .on_conflict_do_nothing()
            .returning(FavoritePlayer.person_id)
        ).first()
        is not None
    )
    conn.commit()
    response.status_code = 201 if created else 200
    return FavoriteResult(player=ref, created=created)


@router.delete("/favorites/{player_id}", status_code=204, summary="Remove a favourite")
def remove_favorite(player_id: PlayerId, current: CurrentUserDep, conn: DbConnection) -> Response:
    """Idempotent: removing a player that is not a favourite also returns 204."""
    conn.execute(
        delete(FavoritePlayer).where(
            FavoritePlayer.user_id == current.user.id, FavoritePlayer.person_id == player_id
        )
    )
    conn.commit()
    return Response(status_code=204)


# --- saved comparisons ---------------------------------------------------------------------------


def _validate(conn: Connection, cfg: dict) -> None:
    """Same rules as /compare, plus existence of players, team and venue."""
    if cfg["player_a"] == cfg["player_b"]:
        raise ApiError(422, "same_player", "Choose two different players to compare.")
    if cfg["date_from"] and cfg["date_to"] and cfg["date_to"] < cfg["date_from"]:
        raise ApiError(422, "invalid_date_range", "'to' must not be earlier than 'from'.")
    if cfg["phase"] is not None and cfg["format"] == "test":
        raise ApiError(
            422, "phase_not_available", "Phase comparisons are only defined for odi and t20i."
        )
    if cfg["innings"] is not None and cfg["format"] != "test" and cfg["innings"] > 2:
        raise ApiError(422, "invalid_filter", "Limited-overs matches have at most 2 innings.")
    player_ref(conn, cfg["player_a"])
    player_ref(conn, cfg["player_b"])
    applied_filters(
        conn, format=cfg["format"], opponent_id=cfg["opponent"], venue_id=cfg["venue"]
    )  # unknown team/venue -> 422


_COLUMNS = {
    "title": "title",
    "player_a": "player_a_id",
    "player_b": "player_b_id",
    "format": "format",
    "date_from": "date_from",
    "date_to": "date_to",
    "opponent": "opponent_id",
    "venue": "venue_id",
    "innings": "innings",
    "phase": "phase",
}


def _owned(conn: Connection, user_id: int, comparison_id: int):
    row = conn.execute(
        select(SavedComparison.__table__).where(
            SavedComparison.id == comparison_id, SavedComparison.user_id == user_id
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "comparison_not_found", "No saved comparison with this ID.")
    return row


def _config_of(row) -> dict:
    return {api: getattr(row, column) for api, column in _COLUMNS.items()}


def _out(conn: Connection, row) -> SavedComparisonOut:
    return SavedComparisonOut(
        id=row.id,
        title=row.title,
        player_a=player_ref(conn, row.player_a_id),
        player_b=player_ref(conn, row.player_b_id),
        filters=applied_filters(
            conn,
            format=row.format,
            date_from=row.date_from,
            date_to=row.date_to,
            opponent_id=row.opponent_id,
            venue_id=row.venue_id,
            innings=row.innings,
            phase=row.phase,
        ),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/comparisons", response_model=SavedComparisonList, summary="My saved comparisons")
def list_comparisons(
    current: CurrentUserDep, conn: DbConnection, page: PageDep
) -> SavedComparisonList:
    total = conn.execute(
        select(func.count())
        .select_from(SavedComparison)
        .where(SavedComparison.user_id == current.user.id)
    ).scalar_one()
    rows = conn.execute(
        select(SavedComparison.__table__)
        .where(SavedComparison.user_id == current.user.id)
        .order_by(SavedComparison.updated_at.desc(), SavedComparison.id.desc())
        .limit(page.page_size)
        .offset(page.offset)
    ).all()
    return SavedComparisonList(
        items=[_out(conn, r) for r in rows], pagination=pagination(page.page, page.page_size, total)
    )


@router.post(
    "/comparisons", response_model=SavedComparisonOut, status_code=201, summary="Save a comparison"
)
def create_comparison(
    body: ComparisonConfig, current: CurrentUserDep, conn: DbConnection
) -> SavedComparisonOut:
    """Stores the configuration only (players and shared filters); results are recomputed when
    the comparison is opened."""
    cfg = body.model_dump()
    _validate(conn, cfg)
    count = conn.execute(
        select(func.count())
        .select_from(SavedComparison)
        .where(SavedComparison.user_id == current.user.id)
    ).scalar_one()
    if count >= MAX_SAVED_COMPARISONS:
        raise ApiError(
            409, "limit_reached", f"You can save up to {MAX_SAVED_COMPARISONS} comparisons."
        )
    new_id = conn.execute(
        insert(SavedComparison)
        .values(user_id=current.user.id, **{_COLUMNS[k]: v for k, v in cfg.items()})
        .returning(SavedComparison.id)
    ).scalar_one()
    conn.commit()
    return _out(conn, _owned(conn, current.user.id, new_id))


@router.get(
    "/comparisons/{comparison_id}",
    response_model=SavedComparisonOut,
    responses={404: {"model": ErrorResponse}},
    summary="A saved comparison",
)
def get_comparison(
    comparison_id: ComparisonId, current: CurrentUserDep, conn: DbConnection
) -> SavedComparisonOut:
    return _out(conn, _owned(conn, current.user.id, comparison_id))


@router.patch(
    "/comparisons/{comparison_id}",
    response_model=SavedComparisonOut,
    responses={404: {"model": ErrorResponse}},
    summary="Update a saved comparison",
)
def update_comparison(
    comparison_id: ComparisonId, body: ComparisonPatch, current: CurrentUserDep, conn: DbConnection
) -> SavedComparisonOut:
    """Partial update. Omitted fields are kept; `null` clears an optional filter. The merged
    configuration is validated exactly like a new one."""
    row = _owned(conn, current.user.id, comparison_id)
    changes = body.model_dump(exclude_unset=True)
    for required in ("player_a", "player_b", "format"):
        if required in changes and changes[required] is None:
            raise ApiError(422, "invalid_filter", f"'{required}' cannot be empty.")
    if "title" in changes:
        changes["title"] = (changes["title"] or "").strip() or None
    cfg = {**_config_of(row), **changes}
    _validate(conn, cfg)
    conn.execute(
        update(SavedComparison)
        .where(SavedComparison.id == comparison_id, SavedComparison.user_id == current.user.id)
        .values(updated_at=func.now(), **{_COLUMNS[k]: v for k, v in changes.items()})
    )
    conn.commit()
    return _out(conn, _owned(conn, current.user.id, comparison_id))


@router.delete(
    "/comparisons/{comparison_id}",
    status_code=204,
    responses={404: {"model": ErrorResponse}},
    summary="Delete a saved comparison",
)
def delete_comparison(
    comparison_id: ComparisonId, current: CurrentUserDep, conn: DbConnection
) -> Response:
    deleted = conn.execute(
        delete(SavedComparison).where(
            SavedComparison.id == comparison_id, SavedComparison.user_id == current.user.id
        )
    ).rowcount
    conn.commit()
    if not deleted:
        raise ApiError(404, "comparison_not_found", "No saved comparison with this ID.")
    return Response(status_code=204)


@router.get(
    "/comparisons/{comparison_id}/result",
    response_model=SavedComparisonResult,
    responses={404: {"model": ErrorResponse}},
    summary="Re-run a saved comparison on current data",
)
def comparison_result(
    comparison_id: ComparisonId, current: CurrentUserDep, conn: DbConnection
) -> SavedComparisonResult:
    """Runs the stored configuration through the same engine as GET /compare."""
    row = _owned(conn, current.user.id, comparison_id)
    query = StatsQuery(
        FormatName(row.format),
        row.date_from,
        row.date_to,
        row.opponent_id,
        row.venue_id,
        row.innings,
    )
    result = run_comparison(
        conn, row.player_a_id, row.player_b_id, query, Phase(row.phase) if row.phase else None
    )
    return SavedComparisonResult(saved=_out(conn, row), result=result)


# --- password and account ------------------------------------------------------------------------


@router.post(
    "/password",
    response_model=ChangePasswordResult,
    responses={422: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
    summary="Change my password",
)
def change_password(
    body: ChangePasswordRequest, current: CurrentUserDep, conn: DbConnection, settings: SettingsDep
) -> ChangePasswordResult:
    """Needs the current password (403 `incorrect_password`, limited per account: 429). The
    new password follows the registration rules (422 `weak_password`). Every other session of
    the account ends; this one stays signed in."""
    ended = service.change_password(
        conn,
        settings,
        user_id=current.user.id,
        session_id=current.session_id,
        current_password=body.current_password,
        new_password=body.new_password,
    )
    return ChangePasswordResult(other_sessions_ended=ended)


@router.post(
    "/delete-account",
    status_code=204,
    responses={422: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
    summary="Delete my account permanently",
)
def delete_account(
    body: DeleteAccountRequest, current: CurrentUserDep, conn: DbConnection, settings: SettingsDep
) -> Response:
    """Needs the current password and `"confirm": "DELETE"`. Deletes the account, its
    favourites, saved comparisons, sessions and reset links in one transaction and clears the
    session cookies. Cricket data and other accounts are not affected. Cannot be undone."""
    service.delete_account(conn, settings, user_id=current.user.id, password=body.password)
    result = Response(status_code=204)
    clear_session_cookies(result, settings)
    return result
