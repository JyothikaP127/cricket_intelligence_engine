"""Version 1 of the public API, mounted at ``/api/v1``.

Feature routers are included here with their own prefix, e.g.
``router.include_router(players.router, prefix="/players")``.
"""

from fastapi import APIRouter

from app.api.v1 import meta
from app.schemas.errors import ErrorResponse
from app.schemas.meta import ApiInfo

API_V1_PREFIX = "/api/v1"

router = APIRouter(
    responses={
        422: {"model": ErrorResponse, "description": "Validation error"},
        500: {"model": ErrorResponse, "description": "Internal error"},
    }
)
# The index endpoint is the prefix itself (GET /api/v1), so it is registered directly rather than
# through an included router (FastAPI rejects an empty prefix together with an empty path).
router.add_api_route(
    "",
    meta.api_info,
    methods=["GET"],
    response_model=ApiInfo,
    tags=["meta"],
    summary="API information",
)
