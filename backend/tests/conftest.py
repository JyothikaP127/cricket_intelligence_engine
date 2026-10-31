"""Shared fixtures.

Unit tests never read the developer's ``.env`` or real environment variables, and never need a
database. PostgreSQL integration tests (marker ``db``) use ``TEST_DATABASE_URL`` only, which must
name a database ending in ``_test``; they are skipped when it is not set.
"""

import os
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from dotenv import dotenv_values
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from app.core.config import REPO_ROOT, Settings, normalise_database_url
from app.main import create_app

SETTINGS_ENV_VARS = (
    "APP_NAME",
    "APP_ENV",
    "LOG_LEVEL",
    "DATABASE_URL",
    "DB_CONNECT_TIMEOUT_SECONDS",
    "CORS_ORIGINS",
    "API_DOCS_ENABLED",
    "CRICSHEET_BASE_URL",
    "DATA_RAW_DIR",
    "DATA_PROCESSED_DIR",
    "IMPORT_FROM_DATE",
    "JWT_SECRET",
    "AUTH_COOKIE_SECURE",
    "AUTH_COOKIE_SAMESITE",
    "AUTH_COOKIE_DOMAIN",
    "TRUSTED_PROXY_SECRET",
    "CLIENT_IP_HEADER",
    "PUBLIC_SITE_URL",
    "EMAIL_BACKEND",
    "EMAIL_FROM",
    "EMAIL_OUTBOX_DIR",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_SECURITY",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
)


@pytest.fixture(autouse=True)
def _isolate_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def make_settings(**overrides: Any) -> Settings:
    """Settings for tests: ignores .env and defaults to APP_ENV=test."""
    return Settings(_env_file=None, **{"app_env": "test", **overrides})


ClientFactory = Callable[..., TestClient]


@pytest.fixture
def client_factory() -> Iterator[ClientFactory]:
    clients: list[TestClient] = []

    def make(
        settings: Settings | None = None,
        configure: Callable[[FastAPI], None] | None = None,
        raise_server_exceptions: bool = True,
    ) -> TestClient:
        app = create_app(settings or make_settings())
        if configure is not None:
            configure(app)
        client = TestClient(app, raise_server_exceptions=raise_server_exceptions)
        client.__enter__()  # runs the lifespan (engine creation/disposal)
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(client_factory: ClientFactory) -> TestClient:
    return client_factory()


@pytest.fixture(scope="session")
def test_database_url() -> str:
    raw = os.environ.get("TEST_DATABASE_URL") or dotenv_values(REPO_ROOT / ".env").get(
        "TEST_DATABASE_URL"
    )
    if not raw:
        pytest.skip("TEST_DATABASE_URL is not set; skipping PostgreSQL integration tests")
    url = normalise_database_url(raw)
    if not (make_url(url).database or "").endswith("_test"):
        pytest.fail("TEST_DATABASE_URL must point to a database whose name ends with '_test'")
    return url
