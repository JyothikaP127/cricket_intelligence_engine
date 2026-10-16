"""``python -m app.services.similarity build [--formats test,odi,t20i]`` (run from ``backend/``).

Rebuilds the derived per-player feature counts used by /players/{id}/similar. Run it after
every import; the API reports the features as stale when the number of imported matches in a
format has changed since the last build.
"""

import argparse
import logging
import sys

from sqlalchemy import create_engine, pool

from app.core.config import get_settings
from app.ingest.formats import parse_formats
from app.services.similarity.build import build_all


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.services.similarity", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="rebuild similarity features")
    build.add_argument("--formats", action="append", metavar="LIST")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    settings = get_settings()
    if settings.database_url is None:
        print("error: DATABASE_URL is not set", file=sys.stderr)
        return 2
    try:
        formats = parse_formats(args.formats)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    engine = create_engine(settings.database_url.get_secret_value(), poolclass=pool.NullPool)
    for r in build_all(engine, formats):
        print(
            f"{r.format:<5} {r.matches:>6} matches {r.deliveries:>9} deliveries "
            f"{r.players:>6} players  {r.seconds:>7.1f} s"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
