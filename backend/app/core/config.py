"""Application settings loaded from environment variables (and an optional .env file).

No credentials are hard-coded here. ``DATABASE_URL`` is optional outside production so the
API can start (and report itself "not ready") without a database.
"""

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent

AppEnv = Literal["development", "test", "production"]
LogLevel = Literal["critical", "error", "warning", "info", "debug"]

_POSTGRES_DRIVERNAMES = {"postgres", "postgresql", "postgresql+psycopg"}


def normalise_database_url(raw: str) -> str:
    """Return a SQLAlchemy URL that uses the psycopg 3 driver.

    Hosting providers (e.g. Neon) hand out ``postgres://`` or ``postgresql://`` URLs; those are
    rewritten to ``postgresql+psycopg://``. Error messages never include the URL itself.
    """
    try:
        url = make_url(raw.strip())
    except ArgumentError:
        raise ValueError("DATABASE_URL is not a valid database URL") from None
    if url.drivername not in _POSTGRES_DRIVERNAMES:
        raise ValueError("DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg://...)")
    return url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # Never echo submitted values (which may contain passwords) in validation errors.
        hide_input_in_errors=True,
    )

    app_name: str = "Cricket Intelligence API"
    app_env: AppEnv = "development"
    log_level: LogLevel = "info"

    database_url: SecretStr | None = None
    db_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)

    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    # None means "enabled except in production".
    api_docs_enabled: bool | None = None

    # --- Data ingestion (Phase 3) -------------------------------------------------------------
    cricsheet_base_url: str = "https://cricsheet.org"
    # Relative paths are resolved against the repository root.
    data_raw_dir: Path = Path("data/raw")
    data_processed_dir: Path = Path("data/processed")
    # Default lower bound (match start date) for validate/import; the CLI can widen it.
    import_from_date: date = date(2023, 1, 1)

    @field_validator("app_env", "log_level", mode="before")
    @classmethod
    def _lowercase(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("api_docs_enabled", "import_from_date", mode="before")
    @classmethod
    def _blank_means_default(cls, value: object, info: ValidationInfo) -> object:
        if isinstance(value, str) and not value.strip():
            return cls.model_fields[info.field_name].get_default(call_default_factory=True)
        return value

    @field_validator("cricsheet_base_url")
    @classmethod
    def _https_only(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("CRICSHEET_BASE_URL must use https://")
        return value.rstrip("/")

    @field_validator("data_raw_dir", "data_processed_dir")
    @classmethod
    def _resolve_against_repo_root(cls, value: Path) -> Path:
        return value if value.is_absolute() else (REPO_ROOT / value).resolve()

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalise_database_url(cls, value: object) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value() if isinstance(value, SecretStr) else str(value)
        if not raw.strip():
            return None
        return SecretStr(normalise_database_url(raw))

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _check_production(self) -> "Settings":
        if self.app_env == "production":
            if self.database_url is None:
                raise ValueError("DATABASE_URL must be set when APP_ENV=production")
            if "*" in self.cors_origins:
                raise ValueError("CORS_ORIGINS must list explicit origins in production")
        return self

    @property
    def docs_enabled(self) -> bool:
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return self.app_env != "production"

    @property
    def database_url_safe(self) -> str | None:
        """The database URL with the password masked, for logs and diagnostics."""
        if self.database_url is None:
            return None
        return make_url(self.database_url.get_secret_value()).render_as_string(hide_password=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
