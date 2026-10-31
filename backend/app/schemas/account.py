"""Request/response models for accounts, favourites and saved comparisons.

Request bodies forbid unknown fields. Responses never include password hashes or tokens (tokens
travel only in HttpOnly cookies; the CSRF token is not a credential on its own).
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.auth.passwords import MAX_PASSWORD_LENGTH, normalise_email
from app.schemas.stats import (
    AppliedFilters,
    ComparisonResponse,
    Pagination,
    PlayerPhoto,
    PlayerRef,
)


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class RegisterRequest(StrictBody):
    email: str = Field(max_length=254, examples=["fan@example.com"])
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH, repr=False)
    display_name: str | None = Field(default=None, max_length=80)

    @field_validator("email")
    @classmethod
    def _normalise_email(cls, value: str) -> str:
        return normalise_email(value)

    @field_validator("display_name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        return value or None


class LoginRequest(StrictBody):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH, repr=False)

    @field_validator("email")
    @classmethod
    def _normalise_email(cls, value: str) -> str:
        return normalise_email(value)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str | None
    created_at: datetime


class SessionResponse(BaseModel):
    user: UserOut
    csrf_token: str = Field(description="Send as X-CSRF-Token on state-changing requests")
    access_expires_at: datetime | None = None
    session_expires_at: datetime | None = None


class PasswordResetRequest(StrictBody):
    email: str = Field(max_length=254, examples=["fan@example.com"])

    @field_validator("email")
    @classmethod
    def _normalise_email(cls, value: str) -> str:
        return normalise_email(value)


class PasswordResetAccepted(BaseModel):
    message: str = Field(description="The same text whether or not the email has an account")


class PasswordResetConfirm(StrictBody):
    token: str = Field(min_length=20, max_length=200, repr=False)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH, repr=False)


class ChangePasswordRequest(StrictBody):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH, repr=False)
    new_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH, repr=False)


class ChangePasswordResult(BaseModel):
    other_sessions_ended: int = Field(description="Sessions on other devices that were ended")


class DeleteAccountRequest(StrictBody):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH, repr=False)
    confirm: Literal["DELETE"] = Field(description='Must be exactly "DELETE"')


# --- favourites ----------------------------------------------------------------------------------


class FavoriteOut(BaseModel):
    player: PlayerRef
    photo: PlayerPhoto | None = Field(default=None, description="Verified photo, if any")
    formats: list[str]
    matches: int
    last_match_date: date | None
    added_at: datetime


class FavoriteListResponse(BaseModel):
    items: list[FavoriteOut]
    total: int


class FavoriteResult(BaseModel):
    player: PlayerRef
    created: bool = Field(description="False when the player was already a favourite")


# --- saved comparisons ---------------------------------------------------------------------------

FormatName = Literal["test", "odi", "t20i", "ipl"]
PhaseName = Literal["powerplay", "middle", "death"]


class ComparisonConfig(StrictBody):
    """Everything needed to re-run a comparison. Filters are shared by both players."""

    title: str | None = Field(default=None, max_length=120)
    player_a: str = Field(pattern=r"^[0-9a-f]{8}$")
    player_b: str = Field(pattern=r"^[0-9a-f]{8}$")
    format: FormatName
    date_from: date | None = Field(default=None, alias="from")
    date_to: date | None = Field(default=None, alias="to")
    opponent: int | None = Field(default=None, ge=1)
    venue: int | None = Field(default=None, ge=1)
    innings: int | None = Field(default=None, ge=1, le=4)
    phase: PhaseName | None = None

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        return value or None


class ComparisonPatch(StrictBody):
    """Partial update; omitted fields keep their saved values, explicit null clears a filter."""

    title: str | None = Field(default=None, max_length=120)
    player_a: str | None = Field(default=None, pattern=r"^[0-9a-f]{8}$")
    player_b: str | None = Field(default=None, pattern=r"^[0-9a-f]{8}$")
    format: FormatName | None = None
    date_from: date | None = Field(default=None, alias="from")
    date_to: date | None = Field(default=None, alias="to")
    opponent: int | None = Field(default=None, ge=1)
    venue: int | None = Field(default=None, ge=1)
    innings: int | None = Field(default=None, ge=1, le=4)
    phase: PhaseName | None = None

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class SavedComparisonOut(BaseModel):
    id: int
    title: str | None
    player_a: PlayerRef
    player_b: PlayerRef
    filters: AppliedFilters
    created_at: datetime
    updated_at: datetime


class SavedComparisonList(BaseModel):
    items: list[SavedComparisonOut]
    pagination: Pagination


class SavedComparisonResult(BaseModel):
    saved: SavedComparisonOut
    result: ComparisonResponse = Field(description="Recomputed now from the imported data")
