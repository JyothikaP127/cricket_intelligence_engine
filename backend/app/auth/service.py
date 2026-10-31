"""Account and session operations. Every function commits its own transaction."""

import random
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Connection, and_, delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.passwords import hash_password, needs_rehash, password_problems, verify_password
from app.auth.tokens import (
    AccessClaims,
    create_access_token,
    csrf_token_for,
    hash_token,
    key_hash,
    new_refresh_token,
    utcnow,
)
from app.core.config import Settings
from app.core.errors import ApiError
from app.models import (
    AuthAttempt,
    FavoritePlayer,
    PasswordResetToken,
    RefreshToken,
    SavedComparison,
    User,
    UserSession,
)

INVALID_CREDENTIALS = "Invalid email or password."


@dataclass
class UserRecord:
    id: int
    email: str
    display_name: str | None
    created_at: datetime


@dataclass
class IssuedSession:
    user: UserRecord
    session_id: uuid.UUID
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime
    session_expires_at: datetime
    csrf_token: str


def _user(row) -> UserRecord:
    return UserRecord(row.id, row.email, row.display_name, row.created_at)


# --- rate limiting -------------------------------------------------------------------------------


def _recent_attempts(conn: Connection, kind: str, key: str, since: datetime) -> int:
    return conn.execute(
        select(func.count())
        .select_from(AuthAttempt)
        .where(
            AuthAttempt.kind == kind,
            AuthAttempt.key_hash == key_hash(key),
            AuthAttempt.created_at >= since,
        )
    ).scalar_one()


def _record_attempt(conn: Connection, kind: str, key: str) -> None:
    conn.execute(insert(AuthAttempt).values(kind=kind, key_hash=key_hash(key)))
    if random.random() < 0.02:  # opportunistic clean-up of old rows  # noqa: S311
        conn.execute(
            delete(AuthAttempt).where(AuthAttempt.created_at < utcnow() - timedelta(days=2))
        )


def _too_many(window_minutes: int) -> ApiError:
    error = ApiError(
        429, "too_many_attempts", "Too many attempts. Please wait a few minutes and try again."
    )
    error.headers = {"Retry-After": str(window_minutes * 60)}
    return error


# --- registration and login ----------------------------------------------------------------------


def register(
    conn: Connection,
    settings: Settings,
    *,
    email: str,
    password: str,
    display_name: str | None,
    ip: str,
    user_agent: str | None,
) -> IssuedSession:
    since = utcnow() - timedelta(hours=1)
    if _recent_attempts(conn, "register_ip", ip, since) >= settings.auth_register_max_per_hour:
        conn.commit()
        raise _too_many(60)
    _record_attempt(conn, "register_ip", ip)
    try:
        row = conn.execute(
            insert(User)
            .values(email=email, password_hash=hash_password(password), display_name=display_name)
            .returning(User.id, User.email, User.display_name, User.created_at)
        ).one()
    except IntegrityError:
        conn.rollback()
        conn.execute(insert(AuthAttempt).values(kind="register_ip", key_hash=key_hash(ip)))
        conn.commit()
        # Registration cannot avoid revealing an existing address without email verification;
        # attempts are rate-limited per IP (documented limitation).
        raise ApiError(409, "email_taken", "An account with this email already exists.") from None
    issued = _create_session(conn, settings, _user(row), user_agent)
    conn.commit()
    return issued


def login(
    conn: Connection,
    settings: Settings,
    *,
    email: str,
    password: str,
    ip: str,
    user_agent: str | None,
) -> IssuedSession:
    since = utcnow() - timedelta(minutes=settings.auth_login_window_minutes)
    if (
        _recent_attempts(conn, "login_email", email, since) >= settings.auth_login_max_failures
        or _recent_attempts(conn, "login_ip", ip, since) >= settings.auth_login_ip_max_failures
    ):
        conn.commit()
        raise _too_many(settings.auth_login_window_minutes)

    row = conn.execute(
        select(
            User.id,
            User.email,
            User.display_name,
            User.created_at,
            User.password_hash,
            User.is_active,
        ).where(User.email == email)
    ).one_or_none()
    # Always verify (a dummy hash for unknown emails) so timing does not reveal accounts.
    ok = verify_password(row.password_hash if row else None, password)
    if not ok or row is None or not row.is_active:
        _record_attempt(conn, "login_email", email)
        _record_attempt(conn, "login_ip", ip)
        conn.commit()
        raise ApiError(401, "invalid_credentials", INVALID_CREDENTIALS)

    updates: dict = {"last_login_at": func.now()}
    if needs_rehash(row.password_hash):
        updates["password_hash"] = hash_password(password)
    conn.execute(update(User).where(User.id == row.id).values(**updates))
    conn.execute(
        delete(AuthAttempt).where(
            AuthAttempt.kind == "login_email", AuthAttempt.key_hash == key_hash(email)
        )
    )
    issued = _create_session(conn, settings, _user(row), user_agent)
    conn.commit()
    return issued


# --- sessions ------------------------------------------------------------------------------------


def _create_session(
    conn: Connection, settings: Settings, user: UserRecord, user_agent: str | None
) -> IssuedSession:
    now = utcnow()
    session_id = uuid.uuid4()
    session_expires = now + timedelta(days=settings.auth_session_max_days)
    conn.execute(
        insert(UserSession).values(
            id=session_id,
            user_id=user.id,
            expires_at=session_expires,
            user_agent=(user_agent or "")[:255] or None,
        )
    )
    return _issue_tokens(conn, settings, user, session_id, session_expires, now)


def _issue_tokens(conn, settings, user, session_id, session_expires, now) -> IssuedSession:
    secret = settings.jwt_secret.get_secret_value()
    access, access_expires = create_access_token(
        user.id, session_id, secret, settings.auth_access_token_minutes, now
    )
    raw_refresh, refresh_hash = new_refresh_token()
    refresh_expires = min(now + timedelta(days=settings.auth_refresh_token_days), session_expires)
    conn.execute(
        insert(RefreshToken).values(
            session_id=session_id, token_hash=refresh_hash, expires_at=refresh_expires
        )
    )
    return IssuedSession(
        user=user,
        session_id=session_id,
        access_token=access,
        access_expires_at=access_expires,
        refresh_token=raw_refresh,
        refresh_expires_at=refresh_expires,
        session_expires_at=session_expires,
        csrf_token=csrf_token_for(session_id, secret),
    )


def refresh(conn: Connection, settings: Settings, raw_token: str | None) -> IssuedSession:
    """Rotate a refresh token. A token that was already used revokes its whole session."""
    if not raw_token:
        raise ApiError(401, "not_authenticated", "Please log in.")
    now = utcnow()
    row = conn.execute(
        select(
            RefreshToken.id,
            RefreshToken.session_id,
            RefreshToken.expires_at,
            RefreshToken.used_at,
            UserSession.expires_at.label("session_expires"),
            UserSession.revoked_at,
            User.id.label("user_id"),
            User.email,
            User.display_name,
            User.created_at,
            User.is_active,
        )
        .join(UserSession, UserSession.id == RefreshToken.session_id)
        .join(User, User.id == UserSession.user_id)
        .where(RefreshToken.token_hash == hash_token(raw_token))
        .with_for_update(of=RefreshToken)
    ).one_or_none()
    if row is None:
        conn.rollback()
        raise ApiError(401, "session_expired", "Your session has ended. Please log in again.")
    if row.used_at is not None:
        _revoke(conn, row.session_id, "token_reuse")
        conn.commit()
        raise ApiError(
            401,
            "session_revoked",
            "This session was ended for security reasons. Please log in again.",
        )
    if (
        row.revoked_at is not None
        or row.expires_at <= now
        or row.session_expires <= now
        or not row.is_active
    ):
        conn.rollback()
        raise ApiError(401, "session_expired", "Your session has ended. Please log in again.")
    conn.execute(update(RefreshToken).where(RefreshToken.id == row.id).values(used_at=now))
    conn.execute(
        update(UserSession).where(UserSession.id == row.session_id).values(last_used_at=now)
    )
    user = UserRecord(row.user_id, row.email, row.display_name, row.created_at)
    issued = _issue_tokens(conn, settings, user, row.session_id, row.session_expires, now)
    conn.commit()
    return issued


def _revoke(conn: Connection, session_id: uuid.UUID, reason: str) -> None:
    conn.execute(
        update(UserSession)
        .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=func.now(), revoked_reason=reason)
    )


def revoke_session(conn: Connection, session_id: uuid.UUID, reason: str = "logout") -> None:
    _revoke(conn, session_id, reason)
    conn.commit()


def revoke_all_sessions(conn: Connection, user_id: int) -> int:
    result = conn.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=func.now(), revoked_reason="logout_all")
    )
    conn.commit()
    return result.rowcount


def session_for_refresh_token(conn: Connection, raw_token: str | None) -> uuid.UUID | None:
    if not raw_token:
        return None
    return conn.execute(
        select(RefreshToken.session_id).where(RefreshToken.token_hash == hash_token(raw_token))
    ).scalar_one_or_none()


def active_session_user(conn: Connection, claims: AccessClaims) -> UserRecord | None:
    """The user if the token's session is live (not revoked, not past its absolute expiry)."""
    row = conn.execute(
        select(User.id, User.email, User.display_name, User.created_at)
        .join(
            UserSession, and_(UserSession.user_id == User.id, UserSession.id == claims.session_id)
        )
        .where(
            User.id == claims.user_id,
            User.is_active.is_(True),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > func.now(),
        )
    ).one_or_none()
    return _user(row) if row else None


# --- password reset ------------------------------------------------------------------------------

RESET_LINK_INVALID_MESSAGE = (
    "This password reset link is invalid or has expired. Request a new one."
)


@dataclass
class ResetLink:
    """A freshly issued reset token for one account (the raw value is only ever emailed)."""

    email: str
    token: str
    expires_at: datetime


def request_password_reset(
    conn: Connection, settings: Settings, *, email: str, ip: str
) -> ResetLink | None:
    """Issue a reset token if ``email`` belongs to an active account.

    The caller answers identically whether or not a link was issued (no account enumeration).
    The per-IP limit raises 429, which reveals nothing about any account; the per-email limit
    drops the request silently so it can be used neither to probe nor to flood one mailbox.
    """
    since = utcnow() - timedelta(hours=1)
    if _recent_attempts(conn, "reset_ip", ip, since) >= settings.password_reset_max_per_ip_per_hour:
        conn.commit()
        raise _too_many(60)
    _record_attempt(conn, "reset_ip", ip)
    over_email_limit = (
        _recent_attempts(conn, "reset_email", email, since)
        >= settings.password_reset_max_per_email_per_hour
    )
    _record_attempt(conn, "reset_email", email)
    user = conn.execute(
        select(User.id, User.email).where(User.email == email, User.is_active.is_(True))
    ).one_or_none()
    if user is None or over_email_limit:
        conn.commit()
        return None
    raw = secrets.token_urlsafe(32)  # 256 bits
    expires = utcnow() + timedelta(minutes=settings.password_reset_token_minutes)
    # Only the newest link works: earlier, unused links of this account stop working.
    conn.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    conn.execute(
        insert(PasswordResetToken).values(
            user_id=user.id, token_hash=hash_token(raw), expires_at=expires
        )
    )
    conn.commit()
    return ResetLink(user.email, raw, expires)


def confirm_password_reset(
    conn: Connection, settings: Settings, *, token: str, password: str, ip: str
) -> None:
    """Set a new password with a valid reset token, then end every session of the account.

    Unknown, expired and already-used tokens get the same 400 and count towards a per-IP limit
    (a 256-bit token cannot be guessed; the limit stops pointless hammering)."""
    since = utcnow() - timedelta(hours=1)
    limit = settings.password_reset_confirm_max_failures_per_ip
    if _recent_attempts(conn, "reset_confirm_ip", ip, since) >= limit:
        conn.commit()
        raise _too_many(60)
    now = utcnow()
    row = conn.execute(
        select(
            PasswordResetToken.id,
            PasswordResetToken.expires_at,
            PasswordResetToken.used_at,
            User.id.label("user_id"),
            User.email,
            User.is_active,
        )
        .join(User, User.id == PasswordResetToken.user_id)
        .where(PasswordResetToken.token_hash == hash_token(token))
        .with_for_update(of=PasswordResetToken)
    ).one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= now or not row.is_active:
        conn.rollback()
        _record_attempt(conn, "reset_confirm_ip", ip)
        conn.commit()
        raise ApiError(400, "invalid_reset_token", RESET_LINK_INVALID_MESSAGE)
    try:
        _check_new_password(password, row.email)  # 422 leaves the token usable for a retry
    except ApiError:
        conn.rollback()
        raise
    conn.execute(
        update(User)
        .where(User.id == row.user_id)
        .values(password_hash=hash_password(password), updated_at=func.now())
    )
    conn.execute(
        update(PasswordResetToken).where(PasswordResetToken.id == row.id).values(used_at=now)
    )
    conn.execute(
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == row.user_id, PasswordResetToken.id != row.id
        )
    )
    _revoke_user_sessions(conn, row.user_id, "password_reset")
    conn.execute(
        delete(AuthAttempt).where(
            AuthAttempt.kind == "login_email", AuthAttempt.key_hash == key_hash(row.email)
        )
    )
    conn.commit()


# --- signed-in account changes -------------------------------------------------------------------


def _check_new_password(password: str, email: str) -> None:
    problems = password_problems(password, email)
    if problems:
        raise ApiError(
            422,
            "weak_password",
            "Choose a stronger password.",
            [{"loc": ["body", "new_password"], "msg": p} for p in problems],
        )


def _revoke_user_sessions(
    conn: Connection, user_id: int, reason: str, keep: uuid.UUID | None = None
) -> int:
    condition = [UserSession.user_id == user_id, UserSession.revoked_at.is_(None)]
    if keep is not None:
        condition.append(UserSession.id != keep)
    return conn.execute(
        update(UserSession).where(*condition).values(revoked_at=func.now(), revoked_reason=reason)
    ).rowcount


def _reauthenticate(conn: Connection, settings: Settings, user_id: int, password: str) -> str:
    """Check the current password of a signed-in user; returns the account email.

    Wrong passwords answer 403 (not 401, which would end the session in the client) and are
    rate-limited per account (429)."""
    since = utcnow() - timedelta(minutes=settings.auth_login_window_minutes)
    key = f"user:{user_id}"
    if _recent_attempts(conn, "reauth_user", key, since) >= settings.auth_reauth_max_failures:
        conn.commit()
        raise _too_many(settings.auth_login_window_minutes)
    row = conn.execute(
        select(User.email, User.password_hash).where(User.id == user_id)
    ).one_or_none()
    if not verify_password(row.password_hash if row else None, password) or row is None:
        _record_attempt(conn, "reauth_user", key)
        conn.commit()
        raise ApiError(403, "incorrect_password", "Your current password is not correct.")
    return row.email


def change_password(
    conn: Connection,
    settings: Settings,
    *,
    user_id: int,
    session_id: uuid.UUID,
    current_password: str,
    new_password: str,
) -> int:
    """Replace the password; every other session ends, this one stays signed in.

    Returns the number of other sessions that were ended."""
    email = _reauthenticate(conn, settings, user_id, current_password)
    if new_password == current_password:
        conn.rollback()
        raise ApiError(
            422,
            "weak_password",
            "Choose a stronger password.",
            [{"loc": ["body", "new_password"], "msg": "Use a different password."}],
        )
    try:
        _check_new_password(new_password, email)
    except ApiError:
        conn.rollback()
        raise
    conn.execute(
        update(User)
        .where(User.id == user_id)
        .values(password_hash=hash_password(new_password), updated_at=func.now())
    )
    ended = _revoke_user_sessions(conn, user_id, "password_changed", keep=session_id)
    conn.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user_id))
    conn.execute(delete(AuthAttempt).where(AuthAttempt.key_hash == key_hash(f"user:{user_id}")))
    conn.commit()
    return ended


@dataclass
class DeletedAccount:
    favorites: int
    saved_comparisons: int
    sessions: int


def delete_account(
    conn: Connection, settings: Settings, *, user_id: int, password: str
) -> DeletedAccount:
    """Permanently delete an account and everything that belongs only to it, in one
    transaction.

    Deleted: favourites, saved comparisons, sessions and their refresh tokens, reset tokens,
    rate-limit counters keyed by the account's email or ID, and the user row. Shared cricket
    data (people, matches, deliveries, statistics) is never touched: user-owned rows only
    reference it, and nothing shared references users. Each table is deleted explicitly rather
    than through cascades, so the effect does not depend on foreign-key settings."""
    email = _reauthenticate(conn, settings, user_id, password)
    try:
        favorites = conn.execute(
            delete(FavoritePlayer).where(FavoritePlayer.user_id == user_id)
        ).rowcount
        saved = conn.execute(
            delete(SavedComparison).where(SavedComparison.user_id == user_id)
        ).rowcount
        sessions = select(UserSession.id).where(UserSession.user_id == user_id)
        conn.execute(delete(RefreshToken).where(RefreshToken.session_id.in_(sessions)))
        ended = conn.execute(delete(UserSession).where(UserSession.user_id == user_id)).rowcount
        conn.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user_id))
        conn.execute(
            delete(AuthAttempt).where(
                AuthAttempt.key_hash.in_([key_hash(email), key_hash(f"user:{user_id}")])
            )
        )
        if conn.execute(delete(User).where(User.id == user_id)).rowcount != 1:
            raise ApiError(404, "account_not_found", "This account no longer exists.")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return DeletedAccount(favorites, saved, ended)
