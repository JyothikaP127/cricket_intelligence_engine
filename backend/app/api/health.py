"""Liveness and readiness probes (outside ``/api/v1`` so hosting health checks stay stable)."""

from fastapi import APIRouter, Response

from app import __version__
from app.api.deps import EngineDep, SettingsDep
from app.schemas.health import HealthResponse, ReadinessChecks, ReadinessResponse
from app.services.health import check_database

router = APIRouter(prefix="/health", tags=["health"])

_NO_STORE = {"Cache-Control": "no-store"}


@router.get("", response_model=HealthResponse, summary="Liveness check")
def health(settings: SettingsDep, response: Response) -> HealthResponse:
    """Returns 200 whenever the API process is running. Does not touch the database."""
    response.headers.update(_NO_STORE)
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=__version__,
        environment=settings.app_env,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness check",
    responses={503: {"model": ReadinessResponse, "description": "A dependency is unavailable"}},
)
def readiness(engine: EngineDep, response: Response) -> ReadinessResponse:
    """Returns 200 when the database answers a query, otherwise 503."""
    response.headers.update(_NO_STORE)
    database = check_database(engine)
    ready = database.status == "ok"
    if not ready:
        response.status_code = 503
    return ReadinessResponse(
        status="ready" if ready else "not_ready",
        checks=ReadinessChecks(database=database),
    )
