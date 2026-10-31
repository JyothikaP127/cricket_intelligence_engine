"""Application settings loaded from environment variables (and an optional .env file).

No credentials are hard-coded here. ``DATABASE_URL`` is optional outside production so the
API can start (and report itself "not ready") without a database.
"""

import secrets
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
    import_from_date: date = date(2000, 1, 1)

    # --- Authentication (Phase 7) -------------------------------------------------------------
    # Signs short-lived access tokens (HS256). Required (>= 32 characters) in production. In
    # development/test an ephemeral random secret is generated when unset, so sessions end when
    # the process restarts; nothing insecure is hard-coded.
    jwt_secret: SecretStr | None = None
    auth_access_token_minutes: int = Field(default=15, ge=1, le=60)
    auth_refresh_token_days: int = Field(default=14, ge=1, le=90)
    auth_session_max_days: int = Field(default=30, ge=1, le=365)  # absolute session lifetime
    # None = Secure cookies in production only (local http://localhost needs non-Secure).
    auth_cookie_secure: bool | None = None
    # "lax" when the frontend is served from the same site (dev proxy / production rewrite);
    # "none" (requires Secure) only for a frontend on a different site.
    auth_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    auth_cookie_domain: str | None = None
    auth_login_max_failures: int = Field(default=5, ge=1, le=100)  # per email per window
    auth_login_ip_max_failures: int = Field(default=30, ge=1, le=1000)  # per IP per window
    auth_login_window_minutes: int = Field(default=15, ge=1, le=1440)
    auth_register_max_per_hour: int = Field(default=10, ge=1, le=1000)  # per IP
    # Wrong current-password attempts (change password, delete account) per user per window.
    auth_reauth_max_failures: int = Field(default=5, ge=1, le=100)

    # --- Password reset and email -------------------------------------------------------------
    # The website origin used to build password-reset links. Never taken from request headers.
    public_site_url: str = "http://localhost:5173"
    # "disabled" (reset unavailable), "file" (development: .eml files in EMAIL_OUTBOX_DIR) or
    # "smtp" (any provider's SMTP relay). Production requires "disabled" or "smtp".
    email_backend: Literal["disabled", "file", "smtp"] = "disabled"
    email_from: str | None = None  # e.g. "Cricket Atlas <no-reply@example.org>"
    email_outbox_dir: Path = Path("data/processed/outbox")
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal["starttls", "ssl"] = "starttls"
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_timeout_seconds: int = Field(default=15, ge=1, le=120)
    password_reset_token_minutes: int = Field(default=30, ge=5, le=120)
    password_reset_max_per_email_per_hour: int = Field(default=3, ge=1, le=50)
    password_reset_max_per_ip_per_hour: int = Field(default=10, ge=1, le=1000)
    # Failed reset-link redemptions (unknown, expired or used tokens) per IP per hour.
    password_reset_confirm_max_failures_per_ip: int = Field(default=10, ge=1, le=1000)

    # --- Reverse proxy (Phase 9) --------------------------------------------------------------
    # When the API is only reachable through the frontend's proxy (e.g. a Vercel rewrite), the
    # proxy adds X-Origin-Secret with this value and the API rejects /api requests without it,
    # so the forwarded client-IP header below cannot be forged by calling the API directly.
    trusted_proxy_secret: SecretStr | None = None
    # Header carrying the visitor's IP, set by that proxy (e.g. "x-real-ip"). Used for per-IP
    # rate limits only together with TRUSTED_PROXY_SECRET; otherwise the socket peer is used.
    client_ip_header: str | None = None

    @field_validator("app_env", "log_level", mode="before")
    @classmethod
    def _lowercase(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator(
        "api_docs_enabled",
        "import_from_date",
        "jwt_secret",
        "auth_cookie_secure",
        "auth_cookie_domain",
        "trusted_proxy_secret",
        "client_ip_header",
        "email_from",
        "smtp_host",
        "smtp_username",
        "smtp_password",
        mode="before",
    )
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

    @field_validator("data_raw_dir", "data_processed_dir", "email_outbox_dir")
    @classmethod
    def _resolve_against_repo_root(cls, value: Path) -> Path:
        return value if value.is_absolute() else (REPO_ROOT / value).resolve()

    @field_validator("public_site_url")
    @classmethod
    def _site_origin(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("https://", "http://")) or "?" in value or "#" in value:
            raise ValueError(
                "PUBLIC_SITE_URL must be an http(s) origin such as https://example.org"
            )
        return value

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
            if self.jwt_secret is None or len(self.jwt_secret.get_secret_value()) < 32:
                raise ValueError("JWT_SECRET (at least 32 characters) is required in production")
            if self.auth_cookie_secure is False:
                raise ValueError("AUTH_COOKIE_SECURE cannot be false in production")
            if self.email_backend == "file":
                raise ValueError("EMAIL_BACKEND=file is for development only")
            if self.email_backend != "disabled" and not self.public_site_url.startswith("https://"):
                raise ValueError("PUBLIC_SITE_URL must use https:// in production")
        if self.email_backend != "disabled" and not self.email_from:
            raise ValueError("EMAIL_FROM is required when EMAIL_BACKEND is enabled")
        if self.email_backend == "smtp" and not (
            self.smtp_host and self.smtp_username and self.smtp_password
        ):
            raise ValueError("EMAIL_BACKEND=smtp requires SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD")
        if self.client_ip_header and self.trusted_proxy_secret is None:
            raise ValueError(
                "CLIENT_IP_HEADER requires TRUSTED_PROXY_SECRET (otherwise the IP can be forged)"
            )
        if (
            self.trusted_proxy_secret is not None
            and len(self.trusted_proxy_secret.get_secret_value()) < 32
        ):
            raise ValueError("TRUSTED_PROXY_SECRET must be at least 32 characters")
        if self.auth_cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("AUTH_COOKIE_SAMESITE=none requires Secure cookies")
        if self.jwt_secret is None:
            object.__setattr__(self, "jwt_secret", SecretStr(secrets.token_urlsafe(48)))
            object.__setattr__(self, "jwt_secret_is_ephemeral", True)
        return self

    jwt_secret_is_ephemeral: bool = Field(default=False, exclude=True)

    @property
    def cookie_secure(self) -> bool:
        if self.auth_cookie_secure is not None:
            return self.auth_cookie_secure
        return self.app_env == "production"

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
