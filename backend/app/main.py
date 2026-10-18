"""FastAPI application factory.

Run locally from ``backend/``::

    uvicorn app.main:create_app --factory --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import health
from app.api.v1.common import register_stats_error_handlers
from app.api.v1.router import API_V1_PREFIX
from app.api.v1.router import router as api_v1_router
from app.core.cache import NoStoreMiddleware
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.proxy import TrustedProxyMiddleware
from app.core.request_id import REQUEST_ID_HEADER, RequestIDMiddleware
from app.db.session import create_db_engine, create_session_factory

DESCRIPTION = """
Cricket analytics API for men's international **Test**, **ODI** and **T20I** cricket, and
the men's **Indian Premier League** (`format=ipl`). IPL statistics are always kept separate:
"all formats" means the three international formats only.

Statistics are calculated from [Cricsheet](https://cricsheet.org) ball-by-ball data
(ODC-BY 1.0) and cover only matches available there.
"""

OPENAPI_TAGS = [
    {"name": "health", "description": "Liveness and readiness probes."},
    {"name": "meta", "description": "API information."},
    {
        "name": "players",
        "description": "Player search, profiles, statistics, history, form, "
        "splits. Statistics cover imported Cricsheet matches only (not complete careers).",
    },
    {
        "name": "comparison",
        "description": "Two-player comparison under one shared set of "
        "filters, and batter-v-bowler matchups.",
    },
    {
        "name": "auth",
        "description": "Accounts and sessions (HttpOnly cookies; send X-CSRF-Token on writes).",
    },
    {"name": "account", "description": "The logged-in user's favourites and saved comparisons."},
    {
        "name": "similarity",
        "description": "Explainable similar players within one format and profile.",
    },
    {
        "name": "matches",
        "description": "Match search, details and scorecards; team and venue "
        "IDs for filters; dataset coverage.",
    },
]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_db_engine(settings) if settings.database_url is not None else None
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine) if engine else None
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()

    docs = settings.docs_enabled
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        lifespan=lifespan,
    )
    app.state.settings = settings

    # Middleware added last runs first: CORS wraps everything, including request IDs; the
    # trusted-proxy check (when configured) runs after a request ID has been assigned.
    if settings.trusted_proxy_secret is not None:
        app.add_middleware(
            TrustedProxyMiddleware, secret=settings.trusted_proxy_secret.get_secret_value()
        )
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(NoStoreMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
        # Credentialed requests are meant for the explicit CORS_ORIGINS ("*" is rejected in
        # production). Account writes are additionally protected by the Origin check (which
        # never treats "*" as a match) and the X-CSRF-Token header (app/auth/http.py).
        allow_credentials=True,
    )
    register_exception_handlers(app)
    register_stats_error_handlers(app)

    app.include_router(health.router)
    app.include_router(api_v1_router, prefix=API_V1_PREFIX)
    return app
