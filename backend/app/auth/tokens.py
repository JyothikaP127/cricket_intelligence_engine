"""Access tokens (HS256 JWT), refresh tokens (opaque) and per-session CSRF tokens."""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

ISSUER = "cricket-intelligence"
ALGORITHM = "HS256"


class InvalidToken(Exception):
    pass


@dataclass(frozen=True)
class AccessClaims:
    user_id: int
    session_id: uuid.UUID
    expires_at: datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def create_access_token(
    user_id: int, session_id: uuid.UUID, secret: str, minutes: int, now: datetime | None = None
) -> tuple[str, datetime]:
    issued = now or utcnow()
    expires = issued + timedelta(minutes=minutes)
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "typ": "access",
        "iss": ISSUER,
        "iat": int(issued.timestamp()),
        "exp": int(expires.timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=ALGORITHM), expires


def decode_access_token(token: str, secret: str, *, verify_exp: bool = True) -> AccessClaims:
    """Validate signature, algorithm, issuer, type and (by default) expiry."""
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],  # never accept "none" or other algorithms
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "sid", "iss"], "verify_exp": verify_exp},
        )
        if payload.get("typ") != "access":
            raise InvalidToken("wrong token type")
        return AccessClaims(
            user_id=int(payload["sub"]),
            session_id=uuid.UUID(payload["sid"]),
            expires_at=datetime.fromtimestamp(payload["exp"], UTC),
        )
    except jwt.ExpiredSignatureError:
        raise InvalidToken("expired") from None
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise InvalidToken("invalid") from None


def new_refresh_token() -> tuple[str, str]:
    """A 256-bit random token and its SHA-256 hash (only the hash is stored)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def csrf_token_for(session_id: uuid.UUID, secret: str) -> str:
    """Per-session CSRF token: HMAC of the session ID. It cannot be forged without the server
    secret and is only ever returned in same-origin/CORS-protected JSON responses."""
    return hmac.new(secret.encode(), f"csrf:{session_id}".encode(), hashlib.sha256).hexdigest()


def csrf_matches(provided: str | None, session_id: uuid.UUID, secret: str) -> bool:
    return bool(provided) and hmac.compare_digest(provided, csrf_token_for(session_id, secret))


def key_hash(value: str) -> str:
    """Stable hash for rate-limit keys (emails, IP addresses) so raw values are not stored."""
    return hashlib.sha256(value.encode()).hexdigest()
