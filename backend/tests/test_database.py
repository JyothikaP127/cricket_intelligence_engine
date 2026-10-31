"""PostgreSQL integration tests: migrations, models and real readiness.

These run only when TEST_DATABASE_URL points at a database whose name ends in ``_test``. They
downgrade that database to an empty schema and upgrade it again.
"""

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from sqlalchemy import Engine, create_engine, inspect, pool, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR
from app.db.base import Base
from app.models import ImportRun
from tests.conftest import ClientFactory, make_settings

pytestmark = pytest.mark.db


def _alembic_config(connection) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


@pytest.fixture
def engine(test_database_url: str) -> Iterator[Engine]:
    engine = create_engine(test_database_url, poolclass=pool.NullPool)
    with engine.begin() as connection:
        config = _alembic_config(connection)
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    yield engine
    engine.dispose()


def test_upgrade_creates_schema(engine: Engine) -> None:
    tables = set(inspect(engine).get_table_names())
    assert {
        "alembic_version",
        "import_runs",
        "import_issues",
        "people",
        "matches",
        "innings",
        "deliveries",
        "wickets",
        "users",
        "user_sessions",
        "refresh_tokens",
        "favorite_players",
        "saved_comparisons",
        "player_format_features",
        "similarity_builds",
        "password_reset_tokens",
        "data_update_runs",
        "source_match_changes",
    } <= tables
    head = ScriptDirectory.from_config(_alembic_config(None)).get_current_head()
    assert head == "0007"
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            head
        )


def test_migration_0002_preserves_existing_import_runs(test_database_url: str) -> None:
    """Upgrading 0001 -> 0002 keeps existing import_runs rows (extended, not recreated)."""
    engine = create_engine(test_database_url, poolclass=pool.NullPool)
    try:
        with engine.begin() as connection:
            config = _alembic_config(connection)
            command.downgrade(config, "base")
            command.upgrade(config, "0001")
            connection.execute(
                text(
                    "INSERT INTO import_runs (source, dataset, status) "
                    "VALUES ('cricsheet', 'phase2', 'succeeded')"
                )
            )
            command.upgrade(config, "head")
            row = connection.execute(
                text("SELECT dataset, status, command, matches_inserted FROM import_runs")
            ).one()
        assert tuple(row) == ("phase2", "succeeded", "import", 0)
    finally:
        engine.dispose()


def test_models_match_migrations(engine: Engine) -> None:
    with engine.connect() as connection:
        diff = compare_metadata(
            MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata
        )
    assert diff == []


def test_downgrade_then_upgrade_is_repeatable(engine: Engine) -> None:
    with engine.begin() as connection:
        command.downgrade(_alembic_config(connection), "base")
    assert "import_runs" not in inspect(engine).get_table_names()
    with engine.begin() as connection:
        command.upgrade(_alembic_config(connection), "head")
    assert "import_runs" in inspect(engine).get_table_names()


def test_import_run_defaults_and_status_constraint(engine: Engine) -> None:
    with Session(engine) as session:
        run = ImportRun(source="cricsheet", dataset="tests_male_json.zip")
        session.add(run)
        session.commit()
        session.refresh(run)
        assert run.status == "running"
        assert run.started_at is not None
        assert (run.files_processed, run.files_skipped) == (0, 0)
        assert run.finished_at is None

        session.add(ImportRun(source="cricsheet", dataset="x", status="bogus"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_readiness_with_real_database(
    engine: Engine, test_database_url: str, client_factory: ClientFactory
) -> None:
    response = client_factory(make_settings(database_url=test_database_url)).get("/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"]["database"]["status"] == "ok"


def test_db_session_dependency_with_real_database(
    engine: Engine, test_database_url: str, client_factory: ClientFactory
) -> None:
    def configure(app: FastAPI) -> None:
        from app.api.deps import DbSession

        @app.get("/api/v1/_test/db-count")
        def count(session: DbSession) -> dict[str, int]:
            return {"runs": session.query(ImportRun).count()}

    client = client_factory(make_settings(database_url=test_database_url), configure=configure)
    response = client.get("/api/v1/_test/db-count")
    assert response.status_code == 200
    assert response.json() == {"runs": 0}
