"""Trusted frontend proxy: origin secret enforcement and client-IP selection (no database)."""

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth.http import client_ip
from app.main import create_app
from tests.conftest import make_settings

SECRET = "s" * 40


def test_without_a_secret_the_api_is_open_as_before() -> None:
    with TestClient(create_app(make_settings())) as client:
        assert client.get("/api/v1").status_code == 200


def test_api_requires_the_origin_secret_but_health_does_not() -> None:
    with TestClient(create_app(make_settings(trusted_proxy_secret=SECRET))) as client:
        missing = client.get("/api/v1")
        assert missing.status_code == 403
        body = missing.json()["error"]
        assert body["code"] == "direct_access_forbidden"
        assert body["request_id"] == missing.headers["x-request-id"]
        wrong = client.get("/api/v1", headers={"X-Origin-Secret": SECRET[:-1] + "x"})
        assert wrong.status_code == 403
        assert client.get("/api/v1", headers={"X-Origin-Secret": SECRET}).status_code == 200
        assert client.get("/health").status_code == 200  # platform health checks stay open


def _ip_app(**overrides) -> TestClient:
    app = FastAPI()
    app.state.settings = make_settings(**overrides)

    @app.get("/api/ip")
    def ip(request: Request) -> dict:
        return {"ip": client_ip(request)}

    if "trusted_proxy_secret" in overrides:
        from app.core.proxy import TrustedProxyMiddleware

        app.add_middleware(TrustedProxyMiddleware, secret=overrides["trusted_proxy_secret"])
    return TestClient(app)


def test_client_ip_uses_the_forwarded_header_only_via_the_trusted_proxy() -> None:
    forged = {"X-Real-IP": "203.0.113.9"}
    # No proxy configuration: the header is ignored (socket peer).
    assert _ip_app().get("/api/ip", headers=forged).json()["ip"] == "testclient"
    client = _ip_app(trusted_proxy_secret=SECRET, client_ip_header="x-real-ip")
    trusted = {"X-Origin-Secret": SECRET, "X-Real-IP": "198.51.100.7, 10.0.0.1"}
    assert client.get("/api/ip", headers=trusted).json()["ip"] == "198.51.100.7"
    # Without the header the socket peer is used.
    assert client.get("/api/ip", headers={"X-Origin-Secret": SECRET}).json()["ip"] == "testclient"


def test_proxy_settings_validation() -> None:
    with pytest.raises(ValidationError, match="CLIENT_IP_HEADER requires TRUSTED_PROXY_SECRET"):
        make_settings(client_ip_header="x-real-ip")
    with pytest.raises(ValidationError, match="at least 32 characters"):
        make_settings(trusted_proxy_secret="short")
    blank = make_settings(trusted_proxy_secret="", client_ip_header="")
    assert blank.trusted_proxy_secret is None and blank.client_ip_header is None


def test_api_responses_are_never_cached_by_proxies() -> None:
    with TestClient(create_app(make_settings(trusted_proxy_secret=SECRET))) as client:
        assert client.get("/api/v1", headers={"X-Origin-Secret": SECRET}).headers[
            "cache-control"
        ] == ("no-store")
        assert client.get("/api/v1").headers["cache-control"] == "no-store"  # 403 too
