"""User accounts, sessions, refresh tokens, login throttling, favourites and saved comparisons.

Security notes:
- Passwords are stored only as Argon2id hashes (``password_hash``); never returned by the API.
- Refresh tokens and password-reset tokens are stored only as SHA-256 hashes of 256-bit random
  values.
- Every user-owned row references ``users.id`` and is deleted with the user. No shared cricket
  table references ``users``, so deleting an account never touches cricket data.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)  # normalised, lower case
    display_name: Mapped[str | None] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserSession(Base):
    """A login session. Access tokens carry its ID; revoking it ends the session immediately."""

    __tablename__ = "user_sessions"
    __table_args__ = (Index("ix_user_sessions_user_id", "user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # absolute limit
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(32))
    user_agent: Mapped[str | None] = mapped_column(String(255))


class RefreshToken(Base):
    """One refresh token in a session's rotation chain. Re-using a rotated token revokes the
    whole session (token theft detection)."""

    __tablename__ = "refresh_tokens"
    __table_args__ = (Index("ix_refresh_tokens_session_id", "session_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_sessions.id", ondelete="CASCADE")
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # SHA-256 hex
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


#: Rate-limit counters kept in ``auth_attempts`` (keys are hashed, never raw emails or IPs).
AUTH_ATTEMPT_KINDS = (
    "login_email",
    "login_ip",
    "register_ip",
    "reset_email",  # password-reset requests per email
    "reset_ip",  # password-reset requests per IP
    "reset_confirm_ip",  # failed reset-link redemptions per IP
    "reauth_user",  # wrong current password (change password, delete account) per user
)


class AuthAttempt(Base):
    """Rate-limit events (keys are SHA-256 hashes, not raw values)."""

    __tablename__ = "auth_attempts"
    __table_args__ = (
        CheckConstraint(f"kind IN {AUTH_ATTEMPT_KINDS}", name="kind_valid"),
        Index("ix_auth_attempts_lookup", "kind", "key_hash", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PasswordResetToken(Base):
    """A single-use password-reset link. Only the SHA-256 hash of the 256-bit token is stored;
    a newer request, a successful reset and account deletion all remove a user's tokens."""

    __tablename__ = "password_reset_tokens"
    __table_args__ = (Index("ix_password_reset_tokens_user_id", "user_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FavoritePlayer(Base):
    __tablename__ = "favorite_players"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SavedComparison(Base):
    """A comparison configuration (never its results: those are recomputed on demand)."""

    __tablename__ = "saved_comparisons"
    __table_args__ = (
        CheckConstraint("player_a_id <> player_b_id", name="different_players"),
        CheckConstraint("format IN ('test', 'odi', 't20i', 'ipl')", name="format_valid"),
        CheckConstraint(
            "date_to IS NULL OR date_from IS NULL OR date_to >= date_from", name="dates_ordered"
        ),
        CheckConstraint("innings IS NULL OR innings BETWEEN 1 AND 4", name="innings_valid"),
        CheckConstraint(
            "phase IS NULL OR (phase IN ('powerplay', 'middle', 'death') AND format <> 'test')",
            name="phase_valid",
        ),
        Index("ix_saved_comparisons_user_updated", "user_id", "updated_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str | None] = mapped_column(String(120))
    player_a_id: Mapped[str] = mapped_column(ForeignKey("people.id"))
    player_b_id: Mapped[str] = mapped_column(ForeignKey("people.id"))
    format: Mapped[str] = mapped_column(String(8))
    date_from: Mapped[date | None] = mapped_column(Date)
    date_to: Mapped[date | None] = mapped_column(Date)
    opponent_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    venue_id: Mapped[int | None] = mapped_column(ForeignKey("venues.id"))
    innings: Mapped[int | None] = mapped_column(SmallInteger)
    phase: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
