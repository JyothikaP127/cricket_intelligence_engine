import pytest
from pydantic import ValidationError

from app.core.config import Settings, normalise_database_url
from tests.conftest import make_settings

PASSWORD = "s3cr3t-p4ss"


def test_defaults_without_environment() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_env == "development"
    assert settings.database_url is None
    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.docs_enabled is True
    assert settings.db_connect_timeout_seconds == 5


def test_reads_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "Production")
    monkeypatch.setenv("JWT_SECRET", "j" * 40)
    monkeypatch.setenv("DATABASE_URL", f"postgresql://u:{PASSWORD}@db.example.com/cricket")
    monkeypatch.setenv("CORS_ORIGINS", " https://a.example.com/ , https://b.example.com,, ")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    settings = Settings(_env_file=None)
    assert settings.app_env == "production"
    assert settings.log_level == "debug"
    assert settings.cors_origins == ["https://a.example.com", "https://b.example.com"]
    assert settings.database_url is not None


@pytest.mark.parametrize(
    ("raw", "expected_prefix"),
    [
        ("postgres://u:p@host:5432/db", "postgresql+psycopg://"),
        ("postgresql://u:p@host/db?sslmode=require", "postgresql+psycopg://"),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://"),
    ],
)
def test_database_url_is_normalised_to_psycopg(raw: str, expected_prefix: str) -> None:
    result = normalise_database_url(raw)
    assert result.startswith(expected_prefix)
    assert result.split("://", 1)[1] == raw.split("://", 1)[1]


@pytest.mark.parametrize(
    "raw", ["mysql://u:p@host/db", "sqlite:///x.db", "postgresql+psycopg2://u:p@h/db", "nonsense"]
)
def test_non_postgres_or_invalid_urls_are_rejected(raw: str) -> None:
    with pytest.raises(ValueError, match="DATABASE_URL"):
        normalise_database_url(raw)


def test_blank_database_url_means_not_configured() -> None:
    assert make_settings(database_url="  ").database_url is None


def test_env_file_values_are_read_and_blank_values_use_defaults(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_ENV=development\nDATABASE_URL=\nAPI_DOCS_ENABLED=\nCORS_ORIGINS=http://x.test\n"
        "VITE_API_BASE_URL=http://ignored\n",
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file)
    assert settings.database_url is None
    assert settings.api_docs_enabled is None
    assert settings.docs_enabled is True
    assert settings.cors_origins == ["http://x.test"]


def test_environment_variables_override_env_file(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LOG_LEVEL=warning\n", encoding="utf-8")
    monkeypatch.setenv("LOG_LEVEL", "error")
    assert Settings(_env_file=env_file).log_level == "error"


def test_password_is_never_exposed_in_repr_or_safe_url() -> None:
    settings = make_settings(database_url=f"postgresql://cricket:{PASSWORD}@localhost/cricket")
    assert PASSWORD not in repr(settings)
    assert PASSWORD not in str(settings)
    assert settings.database_url_safe is not None
    assert PASSWORD not in settings.database_url_safe
    assert "***" in settings.database_url_safe
    assert PASSWORD in settings.database_url.get_secret_value()


def test_validation_errors_do_not_echo_the_url() -> None:
    with pytest.raises(ValidationError) as excinfo:
        make_settings(database_url=f"mysql://cricket:{PASSWORD}@localhost/cricket")
    assert PASSWORD not in str(excinfo.value)


def test_production_requires_database_url() -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL must be set"):
        make_settings(app_env="production")


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        make_settings(
            app_env="production",
            database_url="postgresql://u:p@h/db",
            cors_origins="*",
        )


def test_docs_disabled_by_default_in_production_but_can_be_enabled() -> None:
    url = "postgresql://u:p@h/db"
    assert (
        make_settings(app_env="production", database_url=url, jwt_secret="j" * 40).docs_enabled
        is False
    )
    assert (
        make_settings(
            app_env="production", database_url=url, api_docs_enabled=True, jwt_secret="j" * 40
        ).docs_enabled
        is True
    )
    assert make_settings(api_docs_enabled=False).docs_enabled is False


def test_invalid_values_are_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(app_env="staging")
    with pytest.raises(ValidationError):
        make_settings(db_connect_timeout_seconds=0)
