"""Consistent JSON error responses.

Every error body has the shape::

    {"error": {"code": "not_found", "message": "...", "details": [...], "request_id": "..."}}

Internal exception messages are logged, never returned to the client.
"""

import json
import logging
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from app.core.request_id import REQUEST_ID_HEADER

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """An expected error with a stable machine-readable ``code`` (e.g. ``player_not_found``)."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


def _status_slug(status_code: int) -> str:
    try:
        phrase = HTTPStatus(status_code).phrase
    except ValueError:
        return "error"
    return phrase.lower().replace(" ", "_").replace("-", "_").replace("'", "")


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def error_body_json(scope: Scope, code: str, message: str) -> bytes:
    """The standard error envelope as JSON bytes, for responses sent from ASGI middleware."""
    request_id = scope.get("state", {}).get("request_id")
    return json.dumps(
        {"error": {"code": code, "message": message, "request_id": request_id}}
    ).encode()


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {"code": code, "message": message, "request_id": _request_id(request)}
    if details is not None:
        body["details"] = details
    return JSONResponse(status_code=status_code, content={"error": body}, headers=headers)


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return error_response(
        request, exc.status_code, exc.code, exc.message, exc.details, headers=exc.headers
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
    return error_response(
        request, exc.status_code, _status_slug(exc.status_code), message, headers=exc.headers
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    # Only location, message and type: the submitted input is deliberately not echoed back.
    details = [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg", ""), "type": err.get("type", "")}
        for err in exc.errors()
    ]
    return error_response(request, 422, "validation_error", "Request validation failed.", details)


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = _request_id(request)
    logger.exception("Unhandled error (request_id=%s)", request_id, exc_info=exc)
    # This handler runs outside RequestIDMiddleware, so add the header here.
    headers = {REQUEST_ID_HEADER: request_id} if request_id else None
    return error_response(
        request, 500, "internal_error", "An unexpected error occurred.", headers=headers
    )


async def database_unavailable_handler(request: Request, exc: Exception) -> JSONResponse:
    """Connection-level database failures: 503 with no driver details (logged server-side)."""
    logger.warning(
        "Database unavailable (request_id=%s): %s", _request_id(request), type(exc).__name__
    )
    return error_response(
        request, 503, "database_unavailable", "The database is temporarily unavailable."
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(OperationalError, database_unavailable_handler)
    app.add_exception_handler(DBAPIError, _dbapi_error_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)


async def _dbapi_error_handler(request: Request, exc: DBAPIError) -> JSONResponse:
    if exc.connection_invalidated:
        return await database_unavailable_handler(request, exc)
    return await unhandled_exception_handler(request, exc)
