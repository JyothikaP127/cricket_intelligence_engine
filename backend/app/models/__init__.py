"""ORM models. Import every model here so Alembic autogenerate can see it."""

from app.models.delivery import (
    Delivery,
    DeliveryReplacement,
    DeliveryReview,
    Innings,
    InningsAbsentHurt,
    InningsPowerplay,
    Wicket,
    WicketFielder,
)
from app.models.import_run import ImportIssue, ImportRun
from app.models.match import Match, MatchAward, MatchOfficial, MatchPlayer, Team, Venue
from app.models.people import Person, PersonAlias, PersonIdentifier
from app.models.similarity import PlayerFormatFeatures, SimilarityBuild
from app.models.user import (
    AuthAttempt,
    FavoritePlayer,
    RefreshToken,
    SavedComparison,
    User,
    UserSession,
)

__all__ = [
    "AuthAttempt",
    "Delivery",
    "DeliveryReplacement",
    "DeliveryReview",
    "FavoritePlayer",
    "ImportIssue",
    "ImportRun",
    "Innings",
    "InningsAbsentHurt",
    "InningsPowerplay",
    "Match",
    "MatchAward",
    "MatchOfficial",
    "MatchPlayer",
    "Person",
    "PersonAlias",
    "PersonIdentifier",
    "PlayerFormatFeatures",
    "RefreshToken",
    "SavedComparison",
    "SimilarityBuild",
    "Team",
    "User",
    "UserSession",
    "Venue",
    "Wicket",
    "WicketFielder",
]
