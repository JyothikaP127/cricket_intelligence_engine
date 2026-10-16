import logging

LOGGER_NAME = "app"


def configure_logging(level: str) -> None:
    """Configure the application's logger without touching uvicorn's own loggers."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level.upper())
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
