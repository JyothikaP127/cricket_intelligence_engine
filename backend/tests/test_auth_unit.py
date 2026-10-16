"""Password hashing, validation and token primitives (no database)."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import ValidationError

from app.auth.passwords import (
    hash_password,
    needs_rehash,
    normalise_email,
    password_problems,
    verify_password,
)
from app.auth.tokens import (
    InvalidToken,
    create_access_token,
    csrf_matches,
    csrf_token_for,
    decode_access_token,
    hash_token,
    new_refresh_token,
)
from app.schemas.account import ComparisonConfig, LoginRequest, RegisterRequest
from tests.conftest import make_settings

SECRET = "s" * 48
PASSWORD = "Correct horse battery 9"


def test_argon2id_hashing_and_verification() -> None:
    hashed = hash_password(PASSWORD)
    assert hashed.startswith("$argon2id$") and PASSWORD not in hashed
    assert hashed != hash_password(PASSWORD)  # salted
    assert verify_password(hashed, PASSWORD)
    assert not verify_password(hashed, PASSWORD + "x")
    assert not verify_password("not-a-hash", PASSWORD)
    assert not verify_password(None, PASSWORD)  # unknown account: still False (dummy work)
    assert not needs_rehash(hashed)


@pytest.mark.parametrize(
    ("password", "fragment"),
    [
        ("short", "at least 12"),
        ("aaaaaaaaaaaaaa", "variety"),
        ("password1234", "too common"),
        (" leadingspace12", "spaces"),
        ("myname-is-long-pass", "email"),
    ],
)
def test_password_rules(password: str, fragment: str) -> None:
    problems = password_problems(password, "myname@example.com")
    assert any(fragment in p for p in problems), problems


def test_good_password_has_no_problems() -> None:
    assert password_problems(PASSWORD, "fan@example.com") == []


def test_email_normalisation() -> None:
    assert normalise_email("  Fan.Name@Example.COM ") == "fan.name@example.com"
    for bad in ("no-at-sign", "a@", "@b.com", "a b@c.com"):
        with pytest.raises(ValueError, match="valid email"):
            normalise_email(bad)


def test_request_models_reject_unknown_fields_and_hide_input() -> None:
    with pytest.raises(ValidationError):
        LoginRequest.model_validate({"email": "a@b.com", "password": "x", "is_admin": True})
    with pytest.raises(ValidationError) as excinfo:
        RegisterRequest.model_validate({"email": "bad", "password": "secret-value-123"})
    assert "secret-value-123" not in str(excinfo.value)
    cfg = ComparisonConfig.model_validate(
        {
            "player_a": "ba607b88",
            "player_b": "a343262c",
            "format": "odi",
            "from": "2024-01-01",
            "title": "  ",
        }
    )
    assert cfg.title is None and str(cfg.date_from) == "2024-01-01"
    with pytest.raises(ValidationError):
        ComparisonConfig.model_validate({"player_a": "X", "player_b": "a343262c", "format": "odi"})


def test_access_tokens() -> None:
    sid = uuid.uuid4()
    token, expires = create_access_token(42, sid, SECRET, 15)
    claims = decode_access_token(token, SECRET)
    assert (claims.user_id, claims.session_id) == (42, sid)
    assert abs((expires - datetime.now(UTC)) - timedelta(minutes=15)) < timedelta(seconds=5)
    with pytest.raises(InvalidToken):
        decode_access_token(token, "another-secret-" * 4)  # wrong key
    old, _ = create_access_token(42, sid, SECRET, 15, now=datetime.now(UTC) - timedelta(hours=1))
    with pytest.raises(InvalidToken, match="expired"):
        decode_access_token(old, SECRET)
    assert decode_access_token(old, SECRET, verify_exp=False).session_id == sid
    forged = jwt.encode(
        {
            "sub": "42",
            "sid": str(sid),
            "typ": "access",
            "iss": "cricket-intelligence",
            "iat": 1,
            "exp": 9999999999,
        },
        key=None,
        algorithm="none",
    )
    with pytest.raises(InvalidToken):
        decode_access_token(forged, SECRET)  # alg=none is never accepted
    wrong_type = jwt.encode(
        {
            "sub": "42",
            "sid": str(sid),
            "typ": "refresh",
            "iss": "cricket-intelligence",
            "iat": 1,
            "exp": 9999999999,
        },
        SECRET,
        algorithm="HS256",
    )
    with pytest.raises(InvalidToken):
        decode_access_token(wrong_type, SECRET)


def test_refresh_and_csrf_tokens() -> None:
    raw, hashed = new_refresh_token()
    assert len(raw) >= 43 and hashed == hash_token(raw) and raw not in hashed
    sid = uuid.uuid4()
    token = csrf_token_for(sid, SECRET)
    assert csrf_matches(token, sid, SECRET)
    assert not csrf_matches(token, uuid.uuid4(), SECRET)
    assert not csrf_matches(None, sid, SECRET) and not csrf_matches("", sid, SECRET)


def test_auth_settings() -> None:
    dev = make_settings()
    assert dev.jwt_secret_is_ephemeral and not dev.cookie_secure
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        make_settings(app_env="production", database_url="postgresql://u:p@h/d")
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        make_settings(app_env="production", database_url="postgresql://u:p@h/d", jwt_secret="short")
    prod = make_settings(
        app_env="production", database_url="postgresql://u:p@h/d", jwt_secret="x" * 40
    )
    assert prod.cookie_secure and not prod.jwt_secret_is_ephemeral
    with pytest.raises(ValidationError, match="requires Secure"):
        make_settings(auth_cookie_samesite="none")
    with pytest.raises(ValidationError, match="cannot be false"):
        make_settings(
            app_env="production",
            database_url="postgresql://u:p@h/d",
            jwt_secret="x" * 40,
            auth_cookie_secure=False,
        )
    assert "x" * 40 not in repr(prod)
