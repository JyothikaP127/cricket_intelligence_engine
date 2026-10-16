"""Version 1 of the public API, mounted at ``/api/v1``.

Feature routers are included here with their own prefix, e.g.
``router.include_router(players.router, prefix="/players")``.
"""

from fastapi import APIRouter, Depends

from app.api.v1 import auth, compare, matches, me, meta, players, similarity
from app.api.v1.params import strict_query_params
from app.schemas.errors import ErrorResponse
from app.schemas.meta import ApiInfo

API_V1_PREFIX = "/api/v1"

router = APIRouter(
    # Unknown or repeated query parameters are rejected on every v1 endpoint.
    dependencies=[Depends(strict_query_params)],
    responses={
        404: {"model": ErrorResponse, "description": "Player or match not found"},
        422: {"model": ErrorResponse, "description": "Invalid or unknown parameter"},
        500: {"model": ErrorResponse, "description": "Internal error"},
        503: {"model": ErrorResponse, "description": "Database unavailable"},
    },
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

router.include_router(players.router)
router.include_router(similarity.router)
router.include_router(compare.router)
router.include_router(matches.router)
router.include_router(auth.router)
router.include_router(me.router)
