import logging

import pytest
from fastapi import FastAPI
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import OperationalError

from app import __version__
from app.api.deps import get_engine
from tests.conftest import ClientFactory, make_settings

SECRET = "hunter2-db-password"


class _FailingEngine:
    """Stands in for an Engine whose connect() fails with a driver error mentioning a secret."""

    def connect(self) -> None:
        raise OperationalError(
            "SELECT 1", {}, Exception(f"connection failed for password={SECRET} host=db.internal")
        )


def test_health_ok_without_database(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Cricket Intelligence API",
        "version": __version__,
        "environment": "test",
    }
    assert response.headers["cache-control"] == "no-store"


def test_readiness_not_configured_returns_503(client) -> None:
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": {"status": "not_configured", "latency_ms": None}},
    }
    assert response.headers["cache-control"] == "no-store"


def test_readiness_unreachable_database_returns_503_without_leaking(
    client_factory: ClientFactory,
) -> None:
    # Real connection attempt to a closed local port: exercises the driver failure path.
    settings = make_settings(
        database_url=f"postgresql://cricket:{SECRET}@127.0.0.1:1/cricket_intelligence",
        db_connect_timeout_seconds=1,
    )
    response = client_factory(settings).get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["database"]["status"] == "unavailable"
    assert SECRET not in response.text
    assert "127.0.0.1" not in response.text


def test_readiness_driver_error_is_logged_not_returned(
    client_factory: ClientFactory, caplog: pytest.LogCaptureFixture
) -> None:
    def configure(app: FastAPI) -> None:
        app.dependency_overrides[get_engine] = lambda: _FailingEngine()

    with caplog.at_level(logging.WARNING, logger="app.services.health"):
        response = client_factory(configure=configure).get("/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert SECRET not in response.text
    assert "db.internal" not in response.text
    assert "Database readiness check failed: OperationalError" in caplog.text


def test_readiness_ok_with_working_engine(client_factory: ClientFactory) -> None:
    # An in-memory SQLite engine stands in for a reachable database (no PostgreSQL needed);
    # the real PostgreSQL path is covered by tests/test_database.py.
    engine: Engine = create_engine("sqlite://")

    def configure(app: FastAPI) -> None:
        app.dependency_overrides[get_engine] = lambda: engine

    response = client_factory(configure=configure).get("/health/ready")
    engine.dispose()
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["database"]["latency_ms"] >= 0
