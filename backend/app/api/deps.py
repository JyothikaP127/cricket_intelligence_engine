"""Shared FastAPI dependencies. Tests replace these via ``app.dependency_overrides``."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Connection, Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ApiError


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_engine(request: Request) -> Engine | None:
    return getattr(request.app.state, "engine", None)


def get_db_session(request: Request) -> Iterator[Session]:
    session_factory = getattr(request.app.state, "session_factory", None)
    if session_factory is None:
        raise ApiError(503, "database_not_configured", "The database is not configured.")
    with session_factory() as session:
        yield session


def get_db_connection(request: Request) -> Iterator[Connection]:
    """A pooled connection for read-only statistics queries (closed after the request)."""
    engine = get_engine(request)
    if engine is None:
        raise ApiError(503, "database_not_configured", "The database is not configured.")
    with engine.connect() as connection:
        yield connection


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
EngineDep = Annotated[Engine | None, Depends(get_engine)]
DbSession = Annotated[Session, Depends(get_db_session)]
DbConnection = Annotated[Connection, Depends(get_db_connection)]
