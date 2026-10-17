"""GET /players/{player_id}/similar: explainable similar players within one format."""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import DbConnection
from app.api.v1.common import PLAYER_ID_PATTERN, api_format, coverage, source
from app.api.v1.params import FormatName
from app.core.errors import ApiError
from app.schemas.similarity import (
    FeatureSummary,
    MetricDifference,
    MinimumSample,
    SimilaritySample,
    SimilarPlayer,
    SimilarPlayersResponse,
)
from app.schemas.stats import PlayerRef
from app.services.photos import photo_for
from app.services.similarity import MINIMUMS, Profile, SimilarityNotBuilt, SimilarityService
from app.services.similarity.model import PROFILE_FEATURES, Counts, MetricComparison

router = APIRouter(prefix="/players", tags=["similarity"])

METHOD = (
    "Players are compared within one format and one profile (batting, bowling or all-round). "
    "Only players meeting the minimum sample are in the pool. Each feature is standardised "
    "(z-score against the pool mean and standard deviation, clipped to +-3), missing values "
    "are left out rather than filled in, and neighbours are ranked by the root-mean-square "
    "difference of the shared standardised features (ties by player ID). "
    "similarity_score = 100 * exp(-rms_difference)."
)
INTERPRETATION = (
    "Similarity describes how alike two recorded statistical profiles are in the imported "
    "Cricsheet matches for this format. It is not a prediction of future performance and does "
    "not mean the players are equally skilled; samples, eras, opponents and conditions differ."
)


def _sample(c: Counts) -> SimilaritySample:
    return SimilaritySample(
        matches=c.matches,
        batting_innings=c.bat_innings,
        balls_faced=c.bat_balls,
        dismissals=c.bat_dismissals,
        bowling_innings=c.bowl_innings,
        legal_balls_bowled=c.bowl_legal_balls,
        wickets=c.bowl_wickets,
        catches=c.catches,
        stumpings=c.stumpings,
    )


def _pair(m: MetricComparison) -> str:
    return f"{m.label} ({m.player_value:.1f} v {m.candidate_value:.1f})"


def _explanation(closest: list[MetricComparison], largest: list[MetricComparison]) -> str:
    text = "Closest on " + " and ".join(_pair(m) for m in closest) + "."
    if largest:
        text += " Largest gap: " + "; ".join(_pair(m) for m in largest) + "."
    else:
        text += " No metric differs by half a standard deviation or more."
    return text


@router.get(
    "/{player_id}/similar",
    response_model=SimilarPlayersResponse,
    summary="Similar players in one format",
)
def similar_players(
    conn: DbConnection,
    player_id: Annotated[
        str,
        Path(pattern=PLAYER_ID_PATTERN, description="Cricsheet person ID", examples=["ba607b88"]),
    ],
    format: Annotated[FormatName, Query(description="test, odi or t20i (required)")],
    profile: Annotated[
        Profile | None,
        Query(
            description="batting, bowling or allround. Default: the player's main role in "
            "this format (if they qualify for both, the one with more balls faced or bowled)."
        ),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=25, description="Number of similar players")] = 10,
    min_innings: Annotated[
        int | None,
        Query(
            ge=1,
            le=200,
            description="Raise the minimum innings (default 10 in every format; lower values "
            "are rejected because small samples make rates unreliable)",
        ),
    ] = None,
) -> SimilarPlayersResponse:
    """The most similar players to `player_id` in one format, with the metrics that make them
    similar or different. Uses all imported matches of the format (no date filters)."""
    service = SimilarityService(conn)
    fmt = format.engine
    floor = MINIMUMS[str(fmt)].innings
    if min_innings is not None and min_innings < floor:
        raise ApiError(
            422,
            "invalid_filter",
            f"min_innings must be at least {floor}: smaller samples make rates unreliable.",
        )
    try:
        result = service.similar(
            player_id, fmt, profile=profile, limit=limit, min_innings=min_innings
        )
    except SimilarityNotBuilt:
        raise ApiError(
            503,
            "similarity_unavailable",
            "Similarity data has not been built for this format yet.",
        ) from None

    outcome = result.outcome
    features = [
        FeatureSummary(
            key=f.key,
            label=f.label,
            player_value=outcome.player_values.get(f.key),
            pool_mean=outcome.feature_stats[f.key].mean if f.key in outcome.feature_stats else None,
            pool_sd=outcome.feature_stats[f.key].sd if f.key in outcome.feature_stats else None,
            higher_means=f.higher_means,
        )
        for f in PROFILE_FEATURES[outcome.profile]
    ]
    results = [
        SimilarPlayer(
            rank=rank,
            player=PlayerRef(id=n.counts.person_id, name=n.counts.name),
            photo=photo_for(n.counts.person_id),
            similarity_score=round(n.score.score, 1),
            rms_difference=round(n.score.rms_difference, 3),
            cosine_similarity=None if n.score.cosine is None else round(n.score.cosine, 3),
            sample=_sample(n.counts),
            metrics=[
                MetricDifference(
                    key=m.key,
                    label=m.label,
                    player_value=round(m.player_value, 2),
                    similar_player_value=round(m.candidate_value, 2),
                    z_difference=round(m.z_difference, 2),
                )
                for m in n.metrics
            ],
            closest_metrics=[m.key for m in n.closest],
            largest_differences=[m.key for m in n.largest_differences],
            explanation=_explanation(n.closest, n.largest_differences),
        )
        for rank, n in enumerate(outcome.neighbours, start=1)
    ]
    m = result.minimums
    return SimilarPlayersResponse(
        player=PlayerRef(id=result.player_id, name=result.name),
        format=api_format(result.format),
        profile=outcome.profile.value,
        available_profiles=[p.value for p in result.available_profiles],
        eligible=outcome.eligible,
        reasons=outcome.shortfalls,
        sample=_sample(result.counts),
        minimum_sample=MinimumSample(
            innings=m.innings,
            batting_balls=m.batting_balls,
            dismissals=m.dismissals,
            bowling_balls=m.bowling_balls,
            wickets=m.wickets,
        ),
        pool_size=outcome.pool_size,
        features=features,
        results=results,
        method=METHOD,
        interpretation=INTERPRETATION,
        features_built_at=result.build.built_at,
        features_stale=result.build.stale,
        coverage=coverage(conn),
        source=source(),
    )
