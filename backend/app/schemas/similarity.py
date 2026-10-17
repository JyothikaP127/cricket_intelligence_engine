"""Response models for GET /players/{player_id}/similar."""

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.meta import DataSource
from app.schemas.stats import ApiModel, Coverage, PlayerPhoto, PlayerRef

ProfileName = Literal["batting", "bowling", "allround"]


class SimilaritySample(ApiModel):
    """The player's sample in this format (all imported matches, no other filters)."""

    matches: int
    batting_innings: int
    balls_faced: int
    dismissals: int
    bowling_innings: int
    legal_balls_bowled: int
    wickets: int
    catches: int
    stumpings: int


class MinimumSample(ApiModel):
    innings: int
    batting_balls: int = Field(description="Balls faced (batting and all-round profiles)")
    dismissals: int = Field(description="Batting and all-round profiles")
    bowling_balls: int = Field(description="Legal balls bowled (bowling and all-round profiles)")
    wickets: int = Field(description="Bowling and all-round profiles")


class FeatureSummary(ApiModel):
    key: str
    label: str
    player_value: float | None = Field(description="null when it cannot be calculated")
    pool_mean: float | None
    pool_sd: float | None
    higher_means: str


class MetricDifference(ApiModel):
    key: str
    label: str
    player_value: float
    similar_player_value: float
    z_difference: float = Field(
        description="Similar player's standardised value minus the player's, in pool SDs"
    )


class SimilarPlayer(ApiModel):
    rank: int
    player: PlayerRef
    photo: PlayerPhoto | None = Field(default=None, description="Verified photo, if any")
    similarity_score: float = Field(
        description="100 * exp(-rms_difference): 100 = identical standardised profile"
    )
    rms_difference: float = Field(
        description="Root-mean-square gap of standardised features, in pool standard deviations"
    )
    cosine_similarity: float | None = Field(
        description="Direction agreement of the standardised profiles (-1..1); ignores magnitude"
    )
    sample: SimilaritySample
    metrics: list[MetricDifference]
    closest_metrics: list[str] = Field(description="Feature keys with the smallest gaps")
    largest_differences: list[str] = Field(
        description="Feature keys with the largest gaps (only gaps of at least 0.5 SD)"
    )
    explanation: str


class SimilarPlayersResponse(ApiModel):
    player: PlayerRef
    format: str
    profile: ProfileName
    available_profiles: list[ProfileName] = Field(
        description="Profiles for which the player meets the minimum sample in this format"
    )
    eligible: bool
    reasons: list[str] = Field(description="Why the player is not eligible (empty if eligible)")
    sample: SimilaritySample
    minimum_sample: MinimumSample
    pool_size: int = Field(description="Eligible players in this format and profile")
    features: list[FeatureSummary]
    results: list[SimilarPlayer]
    method: str
    interpretation: str
    features_built_at: datetime
    features_stale: bool = Field(
        description="True if matches were imported or removed since the features were built"
    )
    coverage: Coverage
    source: DataSource
