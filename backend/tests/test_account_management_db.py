"""Password reset, password change and account deletion against the PostgreSQL test database."""

import email
import hashlib
import logging
import re
from collections.abc import Iterator
from email import policy
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, pool, text

from app.core.config import BACKEND_DIR
from app.ingest.pipeline import Selection, run_import
from app.ingest.sources import MatchFormat
from app.main import create_app
from tests.conftest import make_settings
from tests.ingest_support import build_raw_dir, load_fixture

pytestmark = pytest.mark.db

SECRET = "test-jwt-secret-" * 4
PASSWORD = "Correct horse battery 9"
NEW_PASSWORD = "Another long passphrase 42"
KOHLI = "ba607b88"
MARKRAM = load_fixture("1387604")["info"]["registry"]["people"]["AK Markram"]
USER_TABLES = (
    "users, user_sessions, refresh_tokens, favorite_players, saved_comparisons, auth_attempts, "
    "password_reset_tokens"
)
SHARED_COUNTS = (
    "SELECT (SELECT count(*) FROM matches), (SELECT count(*) FROM deliveries), "
    "(SELECT count(*) FROM people), (SELECT count(*) FROM innings), (SELECT count(*) FROM teams)"
)


@pytest.fixture(scope="module")
def engine(test_database_url: str, tmp_path_factory) -> Iterator[Engine]:
    eng = create_engine(
        test_database_url,
        poolclass=pool.NullPool,
        connect_args={"options": "-c lock_timeout=15000"},
    )
    with eng.begin() as connection:
        config = Config(str(BACKEND_DIR / "alembic.ini"))
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    run_import(
        eng, build_raw_dir(tmp_path_factory.mktemp("raw")), Selection(list(MatchFormat), None, None)
    )
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine: Engine) -> Engine:
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {USER_TABLES} RESTART IDENTITY CASCADE"))
    return engine


@pytest.fixture
def outbox(tmp_path: Path) -> Path:
    return tmp_path / "outbox"


def settings_for(test_database_url: str, outbox: Path, **overrides):
    values = {
        "database_url": test_database_url,
        "jwt_secret": SECRET,
        "email_backend": "file",
        "email_from": "Cricket Atlas <no-reply@example.test>",
        "email_outbox_dir": outbox,
        "public_site_url": "https://atlas.example.test",
        **overrides,
    }
    return make_settings(**values)


@pytest.fixture
def app(db: Engine, test_database_url: str, outbox: Path):
    return create_app(settings_for(test_database_url, outbox))


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


def browser(app) -> TestClient:
    c = TestClient(app)
    c.__enter__()
    return c


def register(c: TestClient, email_address: str = "fan@example.com") -> str:
    r = c.post(
        "/api/v1/auth/register",
        json={"email": email_address, "password": PASSWORD, "display_name": "Fan"},
    )
    assert r.status_code == 201, r.text
    return r.json()["csrf_token"]


def login(c: TestClient, email_address: str = "fan@example.com", password: str = PASSWORD):
    return c.post("/api/v1/auth/login", json={"email": email_address, "password": password})


def err(r, status: int, code: str) -> dict:
    assert r.status_code == status, r.text
    body = r.json()["error"]
    assert body["code"] == code
    return body


def shared_counts(engine: Engine) -> tuple:
    with engine.connect() as conn:
        return tuple(conn.execute(text(SHARED_COUNTS)).one())


def scalar(engine: Engine, sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def sent(outbox: Path) -> list[email.message.EmailMessage]:
    if not outbox.exists():
        return []
    return [
        email.message_from_bytes(p.read_bytes(), policy=policy.default)
        for p in sorted(outbox.glob("*.eml"))
    ]


def token_from(message) -> str:
    body = message.get_body(("plain",)).get_content()
    match = re.search(r"https://atlas\.example\.test/reset-password#token=([A-Za-z0-9_-]+)", body)
    assert match, body
    return match.group(1)


def request_reset(c: TestClient, email_address: str = "fan@example.com"):
    return c.post("/api/v1/auth/password-reset/request", json={"email": email_address})


def confirm(c: TestClient, token: str, password: str = NEW_PASSWORD):
    return c.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "password": password}
    )


# --- password reset ---


def test_reset_answers_the_same_for_known_and_unknown_emails(
    client: TestClient, db: Engine, outbox: Path
) -> None:
    register(client)
    known = request_reset(client, "FAN@example.com")
    unknown = request_reset(client, "nobody@example.com")
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    messages = sent(outbox)
    assert len(messages) == 1 and messages[0]["To"] == "fan@example.com"
    assert messages[0]["Subject"] == "Reset your Cricket Atlas password"
    token = token_from(messages[0])
    assert len(token) >= 43  # 256 bits, URL-safe base64
    stored = scalar(db, "SELECT token_hash FROM password_reset_tokens")
    assert stored == hashlib.sha256(token.encode()).hexdigest() and token not in stored
    assert scalar(db, "SELECT count(*) FROM password_reset_tokens") == 1


def test_reset_flow_sets_the_password_and_ends_every_session(
    app, client: TestClient, db: Engine, outbox: Path
) -> None:
    register(client)
    laptop = browser(app)
    assert login(laptop).status_code == 200
    request_reset(client)
    token = token_from(sent(outbox)[0])

    r = confirm(client, token)
    assert r.status_code == 204
    assert any(h.startswith("ci_access=") for h in r.headers.get_list("set-cookie"))
    # Every existing session ended, including the one that asked for the reset.
    err(laptop.get("/api/v1/auth/session"), 401, "session_expired")
    err(laptop.post("/api/v1/auth/refresh"), 401, "session_expired")
    assert (
        scalar(db, "SELECT count(*) FROM user_sessions WHERE revoked_reason = 'password_reset'")
        == 2
    )
    err(login(client), 401, "invalid_credentials")
    assert login(client, password=NEW_PASSWORD).status_code == 200
    # The link works once.
    err(confirm(client, token, "Yet another passphrase 7"), 400, "invalid_reset_token")


def test_expired_unknown_and_superseded_tokens_are_rejected(
    client: TestClient, db: Engine, outbox: Path
) -> None:
    register(client)
    request_reset(client)
    first = token_from(sent(outbox)[0])
    request_reset(client)
    second = token_from(sent(outbox)[1])
    err(confirm(client, first), 400, "invalid_reset_token")  # superseded by the newer link
    err(confirm(client, "x" * 43), 400, "invalid_reset_token")
    with db.begin() as conn:
        conn.execute(text("UPDATE password_reset_tokens SET expires_at = now() - interval '1s'"))
    err(confirm(client, second), 400, "invalid_reset_token")
    assert login(client).status_code == 200  # the password never changed


def test_weak_password_keeps_the_link_usable(client: TestClient, outbox: Path) -> None:
    register(client)
    request_reset(client)
    token = token_from(sent(outbox)[0])
    body = err(confirm(client, token, "password1234"), 422, "weak_password")
    assert body["details"][0]["loc"] == ["body", "new_password"]
    assert confirm(client, token).status_code == 204


def test_reset_requests_and_redemptions_are_rate_limited(
    db: Engine, test_database_url: str, outbox: Path
) -> None:
    settings = settings_for(
        test_database_url,
        outbox,
        password_reset_max_per_email_per_hour=2,
        password_reset_max_per_ip_per_hour=4,
        password_reset_confirm_max_failures_per_ip=2,
    )
    with TestClient(create_app(settings)) as c:
        register(c)
        for _ in range(3):  # the third exceeds the per-email limit: same answer, no email
            assert request_reset(c).status_code == 202
        assert len(sent(outbox)) == 2
        assert request_reset(c, "other@example.com").status_code == 202
        r = request_reset(c, "third@example.com")
        err(r, 429, "too_many_attempts")
        assert int(r.headers["retry-after"]) > 0
        err(confirm(c, "a" * 43), 400, "invalid_reset_token")
        err(confirm(c, "b" * 43), 400, "invalid_reset_token")
        err(confirm(c, token_from(sent(outbox)[-1])), 429, "too_many_attempts")


def test_reset_is_unavailable_without_an_email_backend(
    db: Engine, test_database_url: str, outbox: Path
) -> None:
    settings = settings_for(test_database_url, outbox, email_backend="disabled", email_from=None)
    with TestClient(create_app(settings)) as c:
        register(c)
        err(request_reset(c), 503, "email_unavailable")
    assert scalar(db, "SELECT count(*) FROM password_reset_tokens") == 0


def test_reset_tokens_never_reach_logs_or_responses(
    client: TestClient, outbox: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    register(client)
    r = request_reset(client)
    token = token_from(sent(outbox)[0])
    assert token not in r.text
    done = confirm(client, token)
    assert token not in done.text
    assert all(token not in record.getMessage() for record in caplog.records)


def test_reset_rejects_foreign_origins(client: TestClient) -> None:
    r = client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "fan@example.com"},
        headers={"Origin": "https://evil.example"},
    )
    err(r, 403, "origin_not_allowed")


# --- change password ---


def change(c: TestClient, csrf: str, current: str, new: str):
    return c.post(
        "/api/v1/me/password",
        json={"current_password": current, "new_password": new},
        headers={"X-CSRF-Token": csrf},
    )


def test_change_password_keeps_this_session_and_ends_the_others(
    app, client: TestClient, db: Engine
) -> None:
    csrf = register(client)
    phone = browser(app)
    assert login(phone).status_code == 200
    r = change(client, csrf, PASSWORD, NEW_PASSWORD)
    assert r.status_code == 200 and r.json() == {"other_sessions_ended": 1}
    assert client.get("/api/v1/auth/session").status_code == 200
    err(phone.get("/api/v1/auth/session"), 401, "session_expired")
    err(login(client), 401, "invalid_credentials")
    assert login(client, password=NEW_PASSWORD).status_code == 200
    stored = scalar(db, "SELECT password_hash FROM users")
    assert stored.startswith("$argon2id$") and NEW_PASSWORD not in stored


def test_change_password_validation_and_limits(db: Engine, test_database_url: str, outbox) -> None:
    with TestClient(create_app(settings_for(test_database_url, outbox))) as c:
        csrf = register(c)
        err(
            c.post(
                "/api/v1/me/password",
                json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
            ),
            403,
            "csrf_failed",
        )
        err(change(c, csrf, PASSWORD, PASSWORD), 422, "weak_password")
        err(change(c, csrf, PASSWORD, "password1234"), 422, "weak_password")
        for _ in range(5):
            err(change(c, csrf, "wrong password!!", NEW_PASSWORD), 403, "incorrect_password")
        err(change(c, csrf, PASSWORD, NEW_PASSWORD), 429, "too_many_attempts")
        # A wrong password never ends the session, and the password was not changed.
        assert c.get("/api/v1/auth/session").status_code == 200
        assert login(c).status_code == 200


def test_change_password_needs_a_session(client: TestClient) -> None:
    err(
        client.post(
            "/api/v1/me/password",
            json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        ),
        401,
        "not_authenticated",
    )


# --- delete account ---


def delete_me(c: TestClient, csrf: str, password: str = PASSWORD, confirm_text: str = "DELETE"):
    return c.post(
        "/api/v1/me/delete-account",
        json={"password": password, "confirm": confirm_text},
        headers={"X-CSRF-Token": csrf},
    )


def save_things(c: TestClient, csrf: str) -> None:
    headers = {"X-CSRF-Token": csrf}
    assert c.put(f"/api/v1/me/favorites/{KOHLI}", headers=headers).status_code == 201
    r = c.post(
        "/api/v1/me/comparisons",
        json={"player_a": KOHLI, "player_b": MARKRAM, "format": "test"},
        headers=headers,
    )
    assert r.status_code == 201, r.text


def test_delete_account_removes_only_that_users_records(
    app, client: TestClient, db: Engine, outbox: Path
) -> None:
    csrf = register(client)
    save_things(client, csrf)
    request_reset(client)  # leaves a reset token behind
    other = browser(app)
    other_csrf = register(other, "other@example.com")
    save_things(other, other_csrf)
    second_device = browser(app)
    assert login(second_device).status_code == 200
    shared_before = shared_counts(db)
    refresh_cookie = client.cookies.get("ci_refresh")

    r = delete_me(client, csrf)
    assert r.status_code == 204
    cleared = r.headers.get_list("set-cookie")
    assert any(h.startswith("ci_access=") and "Max-Age=0" in h for h in cleared)

    user_id = 1
    for table, column in (
        ("users", "id"),
        ("favorite_players", "user_id"),
        ("saved_comparisons", "user_id"),
        ("user_sessions", "user_id"),
        ("password_reset_tokens", "user_id"),
    ):
        sql = f"SELECT count(*) FROM {table} WHERE {column} = :u"  # noqa: S608 - fixed names
        assert scalar(db, sql, u=user_id) == 0
    assert scalar(db, "SELECT count(*) FROM refresh_tokens") == 1  # the other user's only
    email_hash = hashlib.sha256(b"fan@example.com").hexdigest()
    assert scalar(db, "SELECT count(*) FROM auth_attempts WHERE key_hash = :k", k=email_hash) == 0
    # The other account and all cricket data are untouched.
    assert scalar(db, "SELECT count(*) FROM favorite_players WHERE user_id = 2") == 1
    assert scalar(db, "SELECT count(*) FROM saved_comparisons WHERE user_id = 2") == 1
    assert other.get("/api/v1/me/favorites").status_code == 200
    assert shared_counts(db) == shared_before and shared_before[1] > 0
    assert client.get(f"/api/v1/players/{KOHLI}").status_code == 200

    # Old cookies and devices cannot be used any more, and the account cannot log in.
    err(second_device.get("/api/v1/me/favorites"), 401, "session_expired")
    stale = TestClient(app)
    stale.cookies.set("ci_refresh", refresh_cookie, path="/api/v1/auth")
    err(stale.post("/api/v1/auth/refresh"), 401, "session_expired")
    err(login(client), 401, "invalid_credentials")
    # The address is free again.
    register(client)


def test_delete_account_requires_confirmation_and_the_password(client: TestClient, db) -> None:
    csrf = register(client)
    err(delete_me(client, csrf, confirm_text="delete"), 422, "validation_error")
    err(delete_me(client, csrf, password="not my password!"), 403, "incorrect_password")
    err(
        client.post("/api/v1/me/delete-account", json={"password": PASSWORD, "confirm": "DELETE"}),
        403,
        "csrf_failed",
    )
    assert scalar(db, "SELECT count(*) FROM users") == 1
    assert client.get("/api/v1/auth/session").status_code == 200


def test_delete_account_is_all_or_nothing(app, db: Engine) -> None:
    """A failure part-way (simulated by a trigger on users) leaves every record in place."""
    with TestClient(app, raise_server_exceptions=False) as c:
        csrf = register(c)
        save_things(c, csrf)
        with db.begin() as conn:
            conn.execute(
                text(
                    "CREATE FUNCTION refuse_user_delete() RETURNS trigger AS $$ BEGIN "
                    "RAISE EXCEPTION 'blocked by test'; END $$ LANGUAGE plpgsql"
                )
            )
            conn.execute(
                text(
                    "CREATE TRIGGER refuse_user_delete BEFORE DELETE ON users "
                    "FOR EACH ROW EXECUTE FUNCTION refuse_user_delete()"
                )
            )
        try:
            assert delete_me(c, csrf).status_code == 500
        finally:
            with db.begin() as conn:
                conn.execute(text("DROP TRIGGER refuse_user_delete ON users"))
                conn.execute(text("DROP FUNCTION refuse_user_delete()"))
        assert scalar(db, "SELECT count(*) FROM favorite_players") == 1
        assert scalar(db, "SELECT count(*) FROM saved_comparisons") == 1
        assert scalar(db, "SELECT count(*) FROM user_sessions WHERE revoked_at IS NULL") == 1
        assert c.get("/api/v1/me/favorites").status_code == 200
