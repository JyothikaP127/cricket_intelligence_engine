"""Build ``player_format_features`` from the imported deliveries.

Matches are streamed in chunks (oldest first) through the statistics engine's own pure functions
(``batting_innings``, ``bowling_innings``, ``fielding_records`` and the ``summarise_*``
functions), so the stored counts are exactly what the player statistics pages would show for
the same player and format with no filters. Only one chunk of deliveries is in memory at a time.

Each format is rebuilt in one transaction (delete + insert + build record), so a failed build
leaves the previous features untouched.
"""

import logging
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Connection, Engine, delete, func, insert, select

from app.ingest.sources import MatchFormat
from app.models import Match, MatchPlayer, PlayerFormatFeatures, SimilarityBuild
from app.services.stats import repository as repo
from app.services.stats.batting import batting_innings, summarise_batting
from app.services.stats.bowling import bowling_innings, summarise_bowling
from app.services.stats.fielding import fielding_records
from app.services.stats.models import BattingInnings, BowlingInnings, FieldingRecord

logger = logging.getLogger(__name__)

# Matches per chunk, sized so a chunk holds roughly 80k deliveries in memory (a Test has about
# 1,900 deliveries, an ODI about 530, a T20I about 230). Results do not depend on the chunk size.
CHUNK_MATCHES = {"TEST": 40, "ODI": 100, "T20I": 200, "IPL": 200}


@dataclass
class BuildResult:
    format: str
    matches: int
    deliveries: int
    players: int
    seconds: float


def _appearances(conn: Connection, fmt: str) -> dict[str, tuple[int, object, object]]:
    """person_id -> (matches listed in, first start date, last start date), as the engine's
    ``appearances`` counts them (one row per match the player was listed in)."""
    rows = conn.execute(
        select(
            MatchPlayer.person_id,
            func.count(),
            func.min(Match.start_date),
            func.max(Match.start_date),
        )
        .join(Match, Match.id == MatchPlayer.match_id)
        .where(Match.format == fmt)
        .group_by(MatchPlayer.person_id)
    )
    return {r[0]: (r[1], r[2], r[3]) for r in rows}


def compute_rows(
    conn: Connection, fmt: str, progress: Callable[[int, int], None] | None = None
) -> tuple[list[dict], int, int]:
    """Feature rows for one format. Returns ``(rows, matches, deliveries)``."""
    match_ids = list(
        conn.execute(
            select(Match.id).where(Match.format == fmt).order_by(Match.start_date, Match.id)
        ).scalars()
    )
    batting: dict[str, list[BattingInnings]] = defaultdict(list)
    bowling: dict[str, list[BowlingInnings]] = defaultdict(list)
    fielding: dict[str, FieldingRecord] = defaultdict(FieldingRecord)
    deliveries = 0
    size = CHUNK_MATCHES.get(fmt, 100)
    for start in range(0, len(match_ids), size):
        chunk = match_ids[start : start + size]
        balls = repo.match_balls(conn, chunk)
        deliveries += len(balls)
        for line in batting_innings(balls):
            batting[line.player_id].append(line)
        for line in bowling_innings(balls):
            bowling[line.player_id].append(line)
        for person_id, record in fielding_records(balls).items():
            total = fielding[person_id]
            total.catches += record.catches
            total.stumpings += record.stumpings
            total.run_out_involvements += record.run_out_involvements
        if progress:
            progress(min(start + size, len(match_ids)), len(match_ids))

    apps = _appearances(conn, fmt)
    rows = []
    for person_id in sorted(set(apps) | set(batting) | set(bowling) | set(fielding)):
        matches, first, last = apps.get(person_id, (0, None, None))
        bat = summarise_batting(batting.get(person_id, ()))
        bowl = summarise_bowling(bowling.get(person_id, ()))
        fld = fielding.get(person_id, FieldingRecord())
        rows.append(
            {
                "person_id": person_id,
                "format": fmt,
                "matches": matches,
                "first_match_date": first,
                "last_match_date": last,
                "bat_innings": bat.innings,
                "bat_runs": bat.runs,
                "bat_balls": bat.balls_faced,
                "bat_dismissals": bat.dismissals,
                "bat_fours": bat.fours,
                "bat_sixes": bat.sixes,
                "bat_dots": bat.dots,
                "bowl_innings": bowl.innings,
                "bowl_legal_balls": bowl.legal_balls,
                "bowl_runs": bowl.runs_conceded,
                "bowl_wickets": bowl.wickets,
                "bowl_dots": bowl.dots,
                "catches": fld.catches,
                "stumpings": fld.stumpings,
                "run_out_involvements": fld.run_out_involvements,
            }
        )
    return rows, len(match_ids), deliveries


def build_format(engine: Engine, fmt: MatchFormat | str) -> BuildResult:
    fmt = str(fmt)
    started = time.perf_counter()

    def progress(done: int, total: int) -> None:
        logger.info("%s: %d/%d matches", fmt, done, total)

    with engine.begin() as conn:  # one transaction: readers see old or new features, never half
        rows, matches, deliveries = compute_rows(conn, fmt, progress)
        conn.execute(delete(PlayerFormatFeatures).where(PlayerFormatFeatures.format == fmt))
        for start in range(0, len(rows), 2000):
            conn.execute(insert(PlayerFormatFeatures), rows[start : start + 2000])
        seconds = round(time.perf_counter() - started, 1)
        conn.execute(delete(SimilarityBuild).where(SimilarityBuild.format == fmt))
        conn.execute(
            insert(SimilarityBuild).values(
                format=fmt,
                matches=matches,
                deliveries=deliveries,
                players=len(rows),
                duration_seconds=seconds,
            )
        )
    return BuildResult(fmt, matches, deliveries, len(rows), seconds)


def build_all(engine: Engine, formats: list[MatchFormat] | None = None) -> list[BuildResult]:
    return [build_format(engine, f) for f in formats or list(MatchFormat)]
