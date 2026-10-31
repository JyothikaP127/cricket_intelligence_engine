"""ORM models. Import every model here so Alembic autogenerate can see it."""

from app.models.data_update import DataUpdateRun, SourceMatchChange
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
    PasswordResetToken,
    RefreshToken,
    SavedComparison,
    User,
    UserSession,
)

__all__ = [
    "AuthAttempt",
    "DataUpdateRun",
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
    "PasswordResetToken",
    "Person",
    "PersonAlias",
    "PersonIdentifier",
    "PlayerFormatFeatures",
    "RefreshToken",
    "SavedComparison",
    "SimilarityBuild",
    "SourceMatchChange",
    "Team",
    "User",
    "UserSession",
    "Venue",
    "Wicket",
    "WicketFielder",
]
