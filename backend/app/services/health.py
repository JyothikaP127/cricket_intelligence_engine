import logging
import time

from sqlalchemy import Engine, text

from app.schemas.health import DatabaseCheck

logger = logging.getLogger(__name__)


def check_database(engine: Engine | None) -> DatabaseCheck:
    """Run ``SELECT 1`` against the database. Never raises; failures are logged server-side."""
    if engine is None:
        return DatabaseCheck(status="not_configured")

    started = time.perf_counter()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1")).scalar_one()
    except Exception as exc:
        # The driver's message can include host/user names (never the password); keep it in
        # server logs only. The client just sees "unavailable".
        logger.warning(
            "Database readiness check failed: %s: %s",
            type(exc).__name__,
            getattr(exc, "orig", None) or exc,
        )
        return DatabaseCheck(status="unavailable")

    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return DatabaseCheck(status="ok", latency_ms=latency_ms)
