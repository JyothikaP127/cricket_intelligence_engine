"""API foundation: /api/v1 routing, error envelope, request IDs, OpenAPI, CORS."""

from fastapi import FastAPI

from app import __version__
from app.api.deps import DbSession
from app.core.errors import ApiError
from tests.conftest import ClientFactory, make_settings

INTERNAL_DETAIL = "boom: internal detail that must not leak"


def _add_test_routes(app: FastAPI) -> None:
    @app.get("/api/v1/_test/items/{item_id}")
    def item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    @app.get("/api/v1/_test/crash")
    def crash() -> None:
        raise RuntimeError(INTERNAL_DETAIL)

    @app.get("/api/v1/_test/missing-player")
    def missing_player() -> None:
        raise ApiError(404, "player_not_found", "No player with that ID.")

    @app.get("/api/v1/_test/db")
    def needs_db(session: DbSession) -> dict[str, bool]:
        return {"ok": session is not None}


def test_api_v1_info(client) -> None:
    response = client.get("/api/v1")
    assert response.status_code == 200
    body = response.json()
    source = body.pop("data_source")
    assert body == {
        "name": "Cricket Intelligence API",
        "version": __version__,
        "api_version": "v1",
        "docs_url": "/docs",
    }
    # The website shows this attribution (required by the ODC-BY licence).
    assert source["name"] == "Cricsheet"
    assert source["licence_url"] == "http://opendatacommons.org/licenses/by/1.0/"
    assert "Cricsheet" in source["attribution"] and "ODC-BY" in source["licence"]


def test_unknown_route_uses_error_envelope(client) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"] == "Not Found"
    assert error["request_id"] == response.headers["x-request-id"]


def test_method_not_allowed(client) -> None:
    response = client.post("/health")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert "allow" in response.headers


def test_validation_error_envelope_does_not_echo_input(client_factory: ClientFactory) -> None:
    client = client_factory(configure=_add_test_routes)
    response = client.get("/api/v1/_test/items/not-a-number")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["loc"] == ["path", "item_id"]
    assert "not-a-number" not in response.text


def test_api_error_has_stable_code(client_factory: ClientFactory) -> None:
    response = client_factory(configure=_add_test_routes).get("/api/v1/_test/missing-player")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "player_not_found"


def test_unhandled_exception_returns_generic_500(client_factory: ClientFactory) -> None:
    client = client_factory(configure=_add_test_routes, raise_server_exceptions=False)
    response = client.get("/api/v1/_test/crash", headers={"X-Request-ID": "trace-123"})
    assert response.status_code == 500
    error = response.json()["error"]
    assert error == {
        "code": "internal_error",
        "message": "An unexpected error occurred.",
        "request_id": "trace-123",
    }
    assert INTERNAL_DETAIL not in response.text
    assert response.headers["x-request-id"] == "trace-123"


def test_db_session_dependency_without_database_returns_503(
    client_factory: ClientFactory,
) -> None:
    response = client_factory(configure=_add_test_routes).get("/api/v1/_test/db")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_not_configured"


def test_request_id_is_echoed_or_generated(client) -> None:
    assert (
        client.get("/health", headers={"X-Request-ID": "abc-123"}).headers["x-request-id"]
        == "abc-123"
    )
    generated = client.get("/health", headers={"X-Request-ID": "bad id\twith spaces"})
    assert generated.headers["x-request-id"] != "bad id\twith spaces"
    assert len(generated.headers["x-request-id"]) == 32


def test_openapi_metadata_and_docs(client) -> None:
    schema = client.get("/openapi.json").json()
    assert schema["info"]["title"] == "Cricket Intelligence API"
    assert schema["info"]["version"] == __version__
    assert {"/health", "/health/ready", "/api/v1"} <= set(schema["paths"])
    assert client.get("/docs").status_code == 200


def test_docs_disabled_in_production(client_factory: ClientFactory) -> None:
    settings = make_settings(
        app_env="production", database_url="postgresql://u:p@127.0.0.1:1/db", jwt_secret="j" * 40
    )
    client = client_factory(settings)
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/api/v1").json()["docs_url"] is None


def test_cors_allows_only_configured_origins(client_factory: ClientFactory) -> None:
    client = client_factory(make_settings(cors_origins="https://app.example.com"))
    allowed = client.options(
        "/api/v1",
        headers={"Origin": "https://app.example.com", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"

    denied = client.get("/api/v1", headers={"Origin": "https://evil.example.com"})
    assert "access-control-allow-origin" not in denied.headers
