"""Accounts, sessions, favourites and saved comparisons against the PostgreSQL test database."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, pool, text

from app.auth.tokens import create_access_token, decode_access_token
from app.core.config import BACKEND_DIR
from app.ingest.pipeline import Selection, run_import
from app.ingest.sources import MatchFormat
from app.main import create_app
from tests.conftest import make_settings
from tests.ingest_support import build_raw_dir, load_fixture

pytestmark = pytest.mark.db

SECRET = "test-jwt-secret-" * 4
PASSWORD = "Correct horse battery 9"
KOHLI = "ba607b88"
MARKRAM = load_fixture("1387604")["info"]["registry"]["people"]["AK Markram"]
USER_TABLES = (
    "users, user_sessions, refresh_tokens, favorite_players, saved_comparisons, auth_attempts"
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


def settings_for(test_database_url: str, **overrides):
    return make_settings(database_url=test_database_url, jwt_secret=SECRET, **overrides)


@pytest.fixture
def app(db: Engine, test_database_url: str):
    return create_app(settings_for(test_database_url))


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


@pytest.fixture
def other(app) -> Iterator[TestClient]:
    """A second browser (separate cookie jar) for cross-user tests."""
    with TestClient(app) as c:
        yield c


def register(c: TestClient, email: str = "fan@example.com", password: str = PASSWORD) -> str:
    r = c.post(
        "/api/v1/auth/register", json={"email": email, "password": password, "display_name": "Fan"}
    )
    assert r.status_code == 201, r.text
    return r.json()["csrf_token"]


def put_cookie(c: TestClient, name: str, value: str, path: str) -> None:
    """Replace a cookie in the client's jar, keeping the domain the server used."""
    domain = next((ck.domain for ck in c.cookies.jar if ck.name == name), "testserver.local")
    for ck in list(c.cookies.jar):
        if ck.name == name:
            c.cookies.jar.clear(ck.domain, ck.path, ck.name)
    c.cookies.set(name, value, domain=domain, path=path)


def err(r, status: int, code: str) -> dict:
    assert r.status_code == status, r.text
    body = r.json()["error"]
    assert body["code"] == code and body["request_id"] == r.headers["x-request-id"]
    return body


def scalar(engine: Engine, sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


# --- registration ---


def test_register_sets_secure_cookies_and_never_returns_hashes(
    client: TestClient, db: Engine
) -> None:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": " Fan@Example.COM ", "password": PASSWORD, "display_name": "  Fan "},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "fan@example.com" and body["user"]["display_name"] == "Fan"
    assert len(body["csrf_token"]) == 64
    assert "password" not in r.text and "argon2" not in r.text
    cookies = r.headers.get_list("set-cookie")
    access = next(c for c in cookies if c.startswith("ci_access="))
    refresh = next(c for c in cookies if c.startswith("ci_refresh="))
    for cookie in (access, refresh):
        assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Secure" not in cookie
    assert "Path=/api;" in access or access.endswith("Path=/api")
    assert "Path=/api/v1/auth" in refresh
    stored = scalar(db, "SELECT password_hash FROM users WHERE email = 'fan@example.com'")
    assert stored.startswith("$argon2id$") and PASSWORD not in stored
    raw_refresh = client.cookies.get("ci_refresh")
    assert (
        scalar(db, "SELECT count(*) FROM refresh_tokens WHERE token_hash = :t", t=raw_refresh) == 0
    )


def test_secure_cookies_in_production_like_settings(db: Engine, test_database_url: str) -> None:
    app = create_app(
        settings_for(test_database_url, auth_cookie_secure=True, auth_cookie_samesite="strict")
    )
    with TestClient(app, base_url="https://testserver") as c:
        r = c.post("/api/v1/auth/register", json={"email": "s@example.com", "password": PASSWORD})
        assert all(
            "Secure" in h and "SameSite=strict" in h for h in r.headers.get_list("set-cookie")
        )


def test_registration_validation(client: TestClient) -> None:
    register(client)
    err(
        client.post(
            "/api/v1/auth/register", json={"email": "FAN@example.com", "password": PASSWORD}
        ),
        409,
        "email_taken",
    )
    weak = err(
        client.post(
            "/api/v1/auth/register", json={"email": "w@example.com", "password": "password1234"}
        ),
        422,
        "weak_password",
    )
    assert weak["details"][0]["loc"] == ["body", "password"]
    bad_email = err(
        client.post("/api/v1/auth/register", json={"email": "nope", "password": PASSWORD}),
        422,
        "validation_error",
    )
    assert PASSWORD not in str(bad_email)  # submitted values are never echoed
    err(
        client.post(
            "/api/v1/auth/register",
            json={"email": "x@example.com", "password": PASSWORD, "is_admin": True},
        ),
        422,
        "validation_error",
    )
    err(
        client.post(
            "/api/v1/auth/register",
            content=b"not json",
            headers={"Content-Type": "application/json"},
        ),
        422,
        "validation_error",
    )


def test_registration_is_rate_limited_per_ip(db: Engine, test_database_url: str) -> None:
    app = create_app(settings_for(test_database_url, auth_register_max_per_hour=2))
    with TestClient(app) as c:
        register(c, "a1@example.com")
        register(c, "a2@example.com")
        r = c.post("/api/v1/auth/register", json={"email": "a3@example.com", "password": PASSWORD})
        err(r, 429, "too_many_attempts")
        assert int(r.headers["retry-after"]) > 0


# --- login ---


def test_login_and_generic_failures(client: TestClient, other: TestClient) -> None:
    register(client)
    r = other.post("/api/v1/auth/login", json={"email": "FAN@example.com", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["email"] == "fan@example.com"
    wrong = err(
        other.post(
            "/api/v1/auth/login", json={"email": "fan@example.com", "password": "wrong password 1"}
        ),
        401,
        "invalid_credentials",
    )
    unknown = err(
        other.post(
            "/api/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
        ),
        401,
        "invalid_credentials",
    )
    assert wrong["message"] == unknown["message"]  # no account enumeration


def test_login_rate_limiting(db: Engine, test_database_url: str) -> None:
    app = create_app(settings_for(test_database_url, auth_login_max_failures=3))
    with TestClient(app) as c:
        register(c)
        c.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "x"})  # leave the session as is
        for _ in range(3):
            err(
                c.post(
                    "/api/v1/auth/login",
                    json={"email": "fan@example.com", "password": "nope nope nope"},
                ),
                401,
                "invalid_credentials",
            )
        blocked = c.post(
            "/api/v1/auth/login", json={"email": "fan@example.com", "password": PASSWORD}
        )
        err(blocked, 429, "too_many_attempts")  # even the right password waits
        assert blocked.headers["retry-after"] == str(15 * 60)
        # Unknown accounts are limited identically (no enumeration through rate limits).
        for _ in range(3):
            c.post(
                "/api/v1/auth/login",
                json={"email": "ghost@example.com", "password": "nope nope nope"},
            )
        err(
            c.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": PASSWORD}),
            429,
            "too_many_attempts",
        )
    assert scalar(db, "SELECT count(*) FROM auth_attempts WHERE key_hash LIKE '%@%'") == 0


def test_successful_login_resets_email_failures(db: Engine, test_database_url: str) -> None:
    app = create_app(settings_for(test_database_url, auth_login_max_failures=2))
    with TestClient(app) as c:
        register(c)
        err(
            c.post(
                "/api/v1/auth/login",
                json={"email": "fan@example.com", "password": "nope nope nope"},
            ),
            401,
            "invalid_credentials",
        )
        assert (
            c.post(
                "/api/v1/auth/login", json={"email": "fan@example.com", "password": PASSWORD}
            ).status_code
            == 200
        )
        err(
            c.post(
                "/api/v1/auth/login",
                json={"email": "fan@example.com", "password": "nope nope nope"},
            ),
            401,
            "invalid_credentials",
        )  # would be 429 without the reset


# --- sessions ---


def test_session_restoration_and_logout(client: TestClient) -> None:
    csrf = register(client)
    session = client.get("/api/v1/auth/session")
    assert session.status_code == 200 and session.json()["csrf_token"] == csrf
    assert session.headers["cache-control"] == "no-store"
    err(client.post("/api/v1/auth/logout"), 403, "csrf_failed")
    r = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 204
    assert any(
        h.startswith('ci_access=""') or "Max-Age=0" in h for h in r.headers.get_list("set-cookie")
    )
    err(client.get("/api/v1/auth/session"), 401, "not_authenticated")
    err(client.post("/api/v1/auth/refresh"), 401, "not_authenticated")
    assert client.post("/api/v1/auth/logout").status_code == 204  # idempotent without a session


def test_logout_revokes_tokens_server_side(client: TestClient, db: Engine) -> None:
    csrf = register(client)
    access, refresh_token = client.cookies.get("ci_access"), client.cookies.get("ci_refresh")
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    # Replaying the old cookies after logout must fail.
    with TestClient(client.app) as thief:
        put_cookie(thief, "ci_access", access, "/api")
        put_cookie(thief, "ci_refresh", refresh_token, "/api/v1/auth")
        err(thief.get("/api/v1/auth/session"), 401, "session_expired")
        err(thief.post("/api/v1/auth/refresh"), 401, "session_expired")
    assert scalar(db, "SELECT revoked_reason FROM user_sessions") == "logout"


def test_refresh_rotation_and_reuse_detection(client: TestClient, db: Engine) -> None:
    csrf = register(client)
    first = client.cookies.get("ci_refresh")
    rotated = client.post("/api/v1/auth/refresh")
    assert rotated.status_code == 200 and rotated.json()["csrf_token"] == csrf
    second = client.cookies.get("ci_refresh")
    assert second != first
    assert client.get("/api/v1/auth/session").status_code == 200
    # An attacker replays the first (already rotated) token: the whole session is revoked.
    with TestClient(client.app) as thief:
        put_cookie(thief, "ci_refresh", first, "/api/v1/auth")
        err(thief.post("/api/v1/auth/refresh"), 401, "session_revoked")
    err(client.get("/api/v1/auth/session"), 401, "session_expired")
    err(client.post("/api/v1/auth/refresh"), 401, "session_expired")
    assert scalar(db, "SELECT revoked_reason FROM user_sessions") == "token_reuse"


def test_expired_access_token_then_refresh(client: TestClient) -> None:
    register(client)
    claims = decode_access_token(client.cookies.get("ci_access"), SECRET)
    expired, _ = create_access_token(
        claims.user_id, claims.session_id, SECRET, 15, now=datetime.now(UTC) - timedelta(hours=1)
    )
    put_cookie(client, "ci_access", expired, "/api")
    err(client.get("/api/v1/auth/session"), 401, "session_expired")
    assert client.post("/api/v1/auth/refresh").status_code == 200
    assert client.get("/api/v1/auth/session").status_code == 200


def test_expired_session_and_refresh_token(client: TestClient, db: Engine) -> None:
    register(client)
    with db.begin() as conn:
        conn.execute(text("UPDATE refresh_tokens SET expires_at = now() - interval '1 minute'"))
    err(client.post("/api/v1/auth/refresh"), 401, "session_expired")
    register(client, "second@example.com")
    with db.begin() as conn:
        conn.execute(text("UPDATE user_sessions SET expires_at = now() - interval '1 minute'"))
    err(client.get("/api/v1/auth/session"), 401, "session_expired")


def test_invalid_and_tampered_tokens(client: TestClient) -> None:
    for value in ("garbage", "a.b.c"):
        put_cookie(client, "ci_access", value, "/api")
        err(client.get("/api/v1/auth/session"), 401, "not_authenticated")
    register(client)
    good = client.cookies.get("ci_access")
    forged = create_access_token(
        999, decode_access_token(good, SECRET).session_id, "not-the-server-secret" * 3, 15
    )[0]
    put_cookie(client, "ci_access", forged, "/api")
    err(client.get("/api/v1/auth/session"), 401, "not_authenticated")
    other_user, _ = create_access_token(
        999, decode_access_token(good, SECRET).session_id, SECRET, 15
    )
    put_cookie(client, "ci_access", other_user, "/api")  # valid signature, wrong user
    err(client.get("/api/v1/auth/session"), 401, "session_expired")


def test_logout_all_ends_every_session(client: TestClient, other: TestClient) -> None:
    csrf = register(client)
    other.post("/api/v1/auth/login", json={"email": "fan@example.com", "password": PASSWORD})
    assert other.get("/api/v1/auth/session").status_code == 200
    assert client.post("/api/v1/auth/logout-all", headers={"X-CSRF-Token": csrf}).status_code == 204
    err(other.get("/api/v1/auth/session"), 401, "session_expired")
    err(other.post("/api/v1/auth/refresh"), 401, "session_expired")


# --- CSRF / origin ---


def test_csrf_and_origin_protection(client: TestClient, other: TestClient) -> None:
    csrf = register(client)
    url = f"/api/v1/me/favorites/{KOHLI}"
    err(client.put(url), 403, "csrf_failed")
    err(client.put(url, headers={"X-CSRF-Token": "0" * 64}), 403, "csrf_failed")
    other_csrf = register(other, "other@example.com")
    err(
        client.put(url, headers={"X-CSRF-Token": other_csrf}), 403, "csrf_failed"
    )  # bound to session
    err(
        client.put(url, headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"}),
        403,
        "origin_not_allowed",
    )
    err(
        client.post(
            "/api/v1/auth/login",
            json={"email": "fan@example.com", "password": PASSWORD},
            headers={"Origin": "https://evil.example"},
        ),
        403,
        "origin_not_allowed",
    )
    ok = client.put(url, headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"})
    assert ok.status_code == 201
    # Reads need no CSRF token.
    assert client.get("/api/v1/me/favorites").status_code == 200


def test_cors_allows_credentials_only_for_configured_origins(client: TestClient) -> None:
    allowed = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-token",
        },
    )
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert allowed.headers["access-control-allow-credentials"] == "true"
    assert "x-csrf-token" in allowed.headers["access-control-allow-headers"].lower()
    denied = client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in denied.headers


# --- public access ---


def test_public_endpoints_need_no_account_and_private_ones_do(client: TestClient) -> None:
    for url in (
        "/api/v1/players?q=kohli",
        f"/api/v1/players/{KOHLI}/stats?format=test",
        "/api/v1/matches",
        "/api/v1/matches/1387604",
        "/api/v1/coverage",
        f"/api/v1/compare?player_a={KOHLI}&player_b={MARKRAM}&format=test",
    ):
        assert client.get(url).status_code == 200, url
    for method, url in (
        ("GET", "/api/v1/me/favorites"),
        ("PUT", f"/api/v1/me/favorites/{KOHLI}"),
        ("GET", "/api/v1/me/comparisons"),
        ("POST", "/api/v1/me/comparisons"),
        ("GET", "/api/v1/me/comparisons/1"),
        ("POST", "/api/v1/auth/logout-all"),
    ):
        err(client.request(method, url), 401, "not_authenticated")


# --- favourites ---


def test_favorites(client: TestClient) -> None:
    h = {"X-CSRF-Token": register(client)}
    assert client.get("/api/v1/me/favorites").json() == {"items": [], "total": 0}
    first = client.put(f"/api/v1/me/favorites/{KOHLI}", headers=h)
    assert first.status_code == 201 and first.json() == {
        "player": {"id": KOHLI, "name": "V Kohli"},
        "created": True,
    }
    again = client.put(f"/api/v1/me/favorites/{KOHLI}", headers=h)
    assert again.status_code == 200 and again.json()["created"] is False
    client.put(f"/api/v1/me/favorites/{MARKRAM}", headers=h)
    listing = client.get("/api/v1/me/favorites").json()
    assert listing["total"] == 2
    kohli = next(i for i in listing["items"] if i["player"]["id"] == KOHLI)
    assert kohli["formats"] == ["test", "ipl"] and kohli["matches"] == 3
    err(client.put("/api/v1/me/favorites/ffffffff", headers=h), 404, "player_not_found")
    err(client.put("/api/v1/me/favorites/NOTANID", headers=h), 422, "validation_error")
    assert client.delete(f"/api/v1/me/favorites/{KOHLI}", headers=h).status_code == 204
    assert (
        client.delete(f"/api/v1/me/favorites/{KOHLI}", headers=h).status_code == 204
    )  # idempotent
    assert [i["player"]["id"] for i in client.get("/api/v1/me/favorites").json()["items"]] == [
        MARKRAM
    ]


def test_favorites_are_private(client: TestClient, other: TestClient) -> None:
    h = {"X-CSRF-Token": register(client)}
    client.put(f"/api/v1/me/favorites/{KOHLI}", headers=h)
    oh = {"X-CSRF-Token": register(other, "other@example.com")}
    assert other.get("/api/v1/me/favorites").json()["total"] == 0
    other.delete(f"/api/v1/me/favorites/{KOHLI}", headers=oh)  # removes only from other's list
    assert client.get("/api/v1/me/favorites").json()["total"] == 1


# --- saved comparisons ---


def config(**overrides) -> dict:
    return {
        "title": "Openers",
        "player_a": KOHLI,
        "player_b": MARKRAM,
        "format": "test",
        "from": "2024-01-01",
        "to": "2024-12-31",
        **overrides,
    }


def test_saved_comparison_crud_and_rerun(client: TestClient) -> None:
    h = {"X-CSRF-Token": register(client)}
    created = client.post("/api/v1/me/comparisons", json=config(), headers=h)
    assert created.status_code == 201, created.text
    saved = created.json()
    assert saved["title"] == "Openers" and saved["player_a"]["name"] == "V Kohli"
    assert saved["filters"]["format"] == "test" and saved["filters"]["from"] == "2024-01-01"
    cid = saved["id"]

    listing = client.get("/api/v1/me/comparisons").json()
    assert [i["id"] for i in listing["items"]] == [cid] and listing["pagination"]["total"] == 1
    assert client.get(f"/api/v1/me/comparisons/{cid}").json()["title"] == "Openers"

    # The result is recomputed from current data with the same engine as GET /compare.
    rerun = client.get(f"/api/v1/me/comparisons/{cid}/result").json()
    live = client.get(
        f"/api/v1/compare?player_a={KOHLI}&player_b={MARKRAM}&format=test"
        "&from=2024-01-01&to=2024-12-31"
    ).json()
    assert rerun["result"]["players"] == live["players"]
    assert rerun["result"]["filters"] == live["filters"]

    patched = client.patch(
        f"/api/v1/me/comparisons/{cid}",
        json={"title": "  Renamed ", "to": None, "innings": 2},
        headers=h,
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["title"] == "Renamed" and body["filters"]["to"] is None
    assert body["filters"]["innings"] == 2 and body["filters"]["from"] == "2024-01-01"
    assert body["updated_at"] >= saved["updated_at"]

    assert client.delete(f"/api/v1/me/comparisons/{cid}", headers=h).status_code == 204
    err(client.get(f"/api/v1/me/comparisons/{cid}"), 404, "comparison_not_found")
    err(client.delete(f"/api/v1/me/comparisons/{cid}", headers=h), 404, "comparison_not_found")


def test_saved_comparison_validation(client: TestClient, db: Engine) -> None:
    h = {"X-CSRF-Token": register(client)}
    post = lambda **o: client.post("/api/v1/me/comparisons", json=config(**o), headers=h)  # noqa: E731
    err(post(player_b=KOHLI), 422, "same_player")
    err(post(**{"from": "2024-02-01", "to": "2024-01-01"}), 422, "invalid_date_range")
    err(post(phase="death"), 422, "phase_not_available")
    err(post(format="odi", innings=3), 422, "invalid_filter")
    err(post(player_b="ffffffff"), 404, "player_not_found")
    err(post(opponent=999999), 422, "unknown_team")
    err(post(venue=999999), 422, "unknown_venue")
    err(post(format="T20"), 422, "validation_error")
    err(post(user_id=12345), 422, "validation_error")  # identity is never taken from the client
    err(post(results={"runs": 1}), 422, "validation_error")  # statistics are never stored
    assert scalar(db, "SELECT count(*) FROM saved_comparisons") == 0
    cid = post().json()["id"]
    err(
        client.patch(f"/api/v1/me/comparisons/{cid}", json={"phase": "death"}, headers=h),
        422,
        "phase_not_available",
    )  # merged config is validated
    err(
        client.patch(f"/api/v1/me/comparisons/{cid}", json={"format": None}, headers=h),
        422,
        "invalid_filter",
    )
    ok = client.patch(
        f"/api/v1/me/comparisons/{cid}", json={"format": "odi", "phase": "death"}, headers=h
    )
    assert ok.status_code == 200 and ok.json()["filters"]["phase"] == "death"


def test_saved_comparisons_are_isolated_between_users(
    client: TestClient, other: TestClient, db: Engine
) -> None:
    h = {"X-CSRF-Token": register(client)}
    cid = client.post("/api/v1/me/comparisons", json=config(), headers=h).json()["id"]
    oh = {"X-CSRF-Token": register(other, "other@example.com")}
    assert other.get("/api/v1/me/comparisons").json()["items"] == []
    err(other.get(f"/api/v1/me/comparisons/{cid}"), 404, "comparison_not_found")
    err(other.get(f"/api/v1/me/comparisons/{cid}/result"), 404, "comparison_not_found")
    err(
        other.patch(f"/api/v1/me/comparisons/{cid}", json={"title": "pwned"}, headers=oh),
        404,
        "comparison_not_found",
    )
    err(other.delete(f"/api/v1/me/comparisons/{cid}", headers=oh), 404, "comparison_not_found")
    # The owner's record is untouched.
    assert client.get(f"/api/v1/me/comparisons/{cid}").json()["title"] == "Openers"
    assert scalar(db, "SELECT count(*) FROM saved_comparisons") == 1
    # Using the owner's CSRF token from the other session does not help.
    err(other.delete(f"/api/v1/me/comparisons/{cid}", headers=h), 403, "csrf_failed")


def test_openapi_never_exposes_password_hashes(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    assert "password_hash" not in str(spec)
    assert set(spec["components"]["schemas"]["UserOut"]["properties"]) == {
        "id",
        "email",
        "display_name",
        "created_at",
    }
