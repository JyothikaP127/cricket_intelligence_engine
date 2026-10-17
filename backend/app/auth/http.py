"""HTTP glue for authentication: cookies, current-user dependency, CSRF and Origin checks.

Cookies (all HttpOnly; Secure and SameSite from settings):
- ``ci_access``  short-lived access token, Path=/api
- ``ci_refresh`` rotating refresh token, Path=/api/v1/auth (sent only to auth endpoints)

State-changing requests made with a session must send ``X-CSRF-Token`` (an HMAC of the session
ID returned by /auth/session, /auth/login and /auth/refresh). Requests whose ``Origin`` header
is not this API's own origin or a configured CORS origin are rejected.
"""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request, Response

from app.api.deps import DbConnection, SettingsDep
from app.auth import service
from app.auth.tokens import InvalidToken, csrf_matches, decode_access_token
from app.core.config import Settings
from app.core.errors import ApiError

ACCESS_COOKIE = "ci_access"
REFRESH_COOKIE = "ci_refresh"
CSRF_HEADER = "X-CSRF-Token"
ACCESS_PATH = "/api"
REFRESH_PATH = "/api/v1/auth"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _cookie_kwargs(settings: Settings) -> dict:
    return {
        "httponly": True,
        "secure": settings.cookie_secure,
        "samesite": settings.auth_cookie_samesite,
        "domain": settings.auth_cookie_domain,
    }


def set_session_cookies(
    response: Response, settings: Settings, issued: service.IssuedSession
) -> None:
    kwargs = _cookie_kwargs(settings)
    access_age = int((issued.access_expires_at - service.utcnow()).total_seconds())
    refresh_age = int((issued.refresh_expires_at - service.utcnow()).total_seconds())
    response.set_cookie(
        ACCESS_COOKIE, issued.access_token, max_age=access_age, path=ACCESS_PATH, **kwargs
    )
    response.set_cookie(
        REFRESH_COOKIE, issued.refresh_token, max_age=refresh_age, path=REFRESH_PATH, **kwargs
    )
    response.headers["Cache-Control"] = "no-store"


def clear_session_cookies(response: Response, settings: Settings) -> None:
    kwargs = _cookie_kwargs(settings)
    response.delete_cookie(ACCESS_COOKIE, path=ACCESS_PATH, **kwargs)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH, **kwargs)


def client_ip(request: Request) -> str:
    """The visitor's IP for per-IP rate limits.

    Behind the trusted frontend proxy (TRUSTED_PROXY_SECRET verified by TrustedProxyMiddleware)
    the first address in CLIENT_IP_HEADER is used; otherwise the socket peer. Without that
    configuration a platform proxy may make every visitor look like the same address, which
    only makes the per-IP limit stricter; a forged header is never trusted.
    """
    settings: Settings = request.app.state.settings
    if settings.client_ip_header and getattr(request.state, "via_trusted_proxy", False):
        forwarded = request.headers.get(settings.client_ip_header, "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first[:64]
    return request.client.host if request.client else "unknown"


def check_origin(request: Request, settings: Settings) -> None:
    """Reject cross-site browser requests from origins that are not explicitly allowed."""
    origin = request.headers.get("origin")
    if origin is None:
        return  # non-browser clients and same-origin navigations; CSRF token still required
    own = f"{request.url.scheme}://{request.url.netloc}"
    if origin.rstrip("/") not in {*settings.cors_origins, own}:
        raise ApiError(403, "origin_not_allowed", "Requests from this origin are not allowed.")


@dataclass
class CurrentUser:
    user: service.UserRecord
    session_id: uuid.UUID


def _authenticate(request: Request, conn, settings: Settings) -> CurrentUser:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise ApiError(401, "not_authenticated", "Please log in.")
    try:
        claims = decode_access_token(token, settings.jwt_secret.get_secret_value())
    except InvalidToken as exc:
        code = "session_expired" if str(exc) == "expired" else "not_authenticated"
        raise ApiError(401, code, "Your session has expired. Please log in again.") from None
    user = service.active_session_user(conn, claims)
    if user is None:
        raise ApiError(401, "session_expired", "Your session has ended. Please log in again.")
    return CurrentUser(user, claims.session_id)


def require_user(request: Request, conn: DbConnection, settings: SettingsDep) -> CurrentUser:
    """Authenticated user for read requests; also enforces CSRF + Origin on unsafe methods."""
    current = _authenticate(request, conn, settings)
    if request.method in UNSAFE_METHODS:
        check_origin(request, settings)
        if not csrf_matches(
            request.headers.get(CSRF_HEADER),
            current.session_id,
            settings.jwt_secret.get_secret_value(),
        ):
            raise ApiError(
                403, "csrf_failed", "Missing or invalid CSRF token. Reload and try again."
            )
    return current


CurrentUserDep = Annotated[CurrentUser, Depends(require_user)]
