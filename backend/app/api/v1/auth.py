"""Account endpoints: register, login, session, refresh, logout, logout everywhere."""

from fastapi import APIRouter, Request, Response

from app.api.deps import DbConnection, SettingsDep
from app.auth import service
from app.auth.http import (
    ACCESS_COOKIE,
    CSRF_HEADER,
    REFRESH_COOKIE,
    CurrentUserDep,
    check_origin,
    clear_session_cookies,
    client_ip,
    set_session_cookies,
)
from app.auth.passwords import password_problems
from app.auth.tokens import InvalidToken, csrf_matches, csrf_token_for, decode_access_token
from app.core.errors import ApiError, error_response
from app.schemas.account import LoginRequest, RegisterRequest, SessionResponse, UserOut
from app.schemas.errors import ErrorResponse

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
)


def _session_response(issued: service.IssuedSession) -> SessionResponse:
    return SessionResponse(
        user=UserOut.model_validate(issued.user),
        csrf_token=issued.csrf_token,
        access_expires_at=issued.access_expires_at,
        session_expires_at=issued.session_expires_at,
    )


@router.post(
    "/register", response_model=SessionResponse, status_code=201, summary="Create an account"
)
def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    conn: DbConnection,
    settings: SettingsDep,
) -> SessionResponse:
    """Creates an account and starts a session (cookies are set). Passwords need at least 12
    characters and must not be common or contain the email name."""
    check_origin(request, settings)
    problems = password_problems(body.password, body.email)
    if problems:
        raise ApiError(
            422,
            "weak_password",
            "Choose a stronger password.",
            [{"loc": ["body", "password"], "msg": p} for p in problems],
        )
    issued = service.register(
        conn,
        settings,
        email=body.email,
        password=body.password,
        display_name=body.display_name,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    set_session_cookies(response, settings, issued)
    return _session_response(issued)


@router.post("/login", response_model=SessionResponse, summary="Log in")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    conn: DbConnection,
    settings: SettingsDep,
) -> SessionResponse:
    """Starts a session. Wrong email and wrong password give the same 401 response; repeated
    failures are rate-limited (429 with Retry-After)."""
    check_origin(request, settings)
    issued = service.login(
        conn,
        settings,
        email=body.email,
        password=body.password,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    set_session_cookies(response, settings, issued)
    return _session_response(issued)


@router.get("/session", response_model=SessionResponse, summary="Current session")
def current_session(
    current: CurrentUserDep, response: Response, settings: SettingsDep
) -> SessionResponse:
    """The logged-in user and the CSRF token for this session (401 when not logged in or the
    access token expired; the client then calls /auth/refresh once)."""
    response.headers["Cache-Control"] = "no-store"
    return SessionResponse(
        user=UserOut.model_validate(current.user),
        csrf_token=csrf_token_for(current.session_id, settings.jwt_secret.get_secret_value()),
    )


@router.post("/refresh", response_model=SessionResponse, summary="Rotate the session tokens")
def refresh(
    request: Request, response: Response, conn: DbConnection, settings: SettingsDep
) -> SessionResponse | Response:
    """Exchanges the refresh cookie for new access and refresh cookies (rotation). Re-using an
    old refresh token ends the session. No CSRF token is needed (the result is unreadable
    cross-origin and only renews the caller's own cookies), but the Origin is checked."""
    check_origin(request, settings)
    try:
        issued = service.refresh(conn, settings, request.cookies.get(REFRESH_COOKIE))
    except ApiError as exc:
        # Return the error directly so the stale cookies are cleared on this response.
        failed = error_response(request, exc.status_code, exc.code, exc.message)
        clear_session_cookies(failed, settings)
        return failed
    set_session_cookies(response, settings, issued)
    return _session_response(issued)


@router.post("/logout", status_code=204, summary="Log out of this session")
def logout(
    request: Request, response: Response, conn: DbConnection, settings: SettingsDep
) -> Response:
    """Revokes the current session (even if its access token has expired) and clears cookies.
    Requires the session's CSRF token; succeeds quietly when there is no session."""
    check_origin(request, settings)
    secret = settings.jwt_secret.get_secret_value()
    session_id = None
    token = request.cookies.get(ACCESS_COOKIE)
    if token:
        try:
            session_id = decode_access_token(token, secret, verify_exp=False).session_id
        except InvalidToken:
            session_id = None
    if session_id is None:
        session_id = service.session_for_refresh_token(conn, request.cookies.get(REFRESH_COOKIE))
    if session_id is not None:
        if not csrf_matches(request.headers.get(CSRF_HEADER), session_id, secret):
            raise ApiError(
                403, "csrf_failed", "Missing or invalid CSRF token. Reload and try again."
            )
        service.revoke_session(conn, session_id)
    result = Response(status_code=204)
    clear_session_cookies(result, settings)
    return result


@router.post("/logout-all", status_code=204, summary="Log out everywhere")
def logout_all(current: CurrentUserDep, conn: DbConnection, settings: SettingsDep) -> Response:
    """Revokes every session of the current user (all devices)."""
    service.revoke_all_sessions(conn, current.user.id)
    result = Response(status_code=204)
    clear_session_cookies(result, settings)
    return result
