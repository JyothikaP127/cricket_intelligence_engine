"""Automatic, idempotent updates from the official Cricsheet archives.

One run (``python -m app.ingest update``, scheduled daily by GitHub Actions when enabled):

1. Takes a PostgreSQL advisory lock, so two runs (scheduled or manual, from any machine) never
   overlap. A run that cannot get the lock exits with ``UpdateBusy``; nothing is recorded.
2. Asks Cricsheet whether each archive changed since the last *processed* version, using the
   ``Last-Modified``/``ETag`` stored in ``data_update_runs`` (conditional GET: unchanged archives
   are not downloaded). A changed archive is downloaded with bounded retries, size limits and
   SHA-256, and validated (zip integrity, member names, README, LICENSE) before use.
3. Hashes every match file in a changed archive and compares it with ``matches.content_sha256``:
   - **new** match IDs are validated and imported;
   - **changed** files of matches already imported are never applied automatically. Their
     difference is measured (the new version is loaded inside a transaction that is always
     rolled back) and recorded in ``source_match_changes`` for an administrator to apply or
     dismiss;
   - unchanged files are skipped.
4. New matches, the register update, the import-run record and the reconciliation and identity
   checks of the new matches all happen in **one transaction**. If any internal check fails,
   the run times out or anything raises, it is rolled back: the published statistics never
   include half an update. Statistics, matchups and coverage are computed from the stored
   deliveries on demand, so they include the new matches as soon as the transaction commits.
5. Rebuilds the similarity features of the formats that gained matches (the API reports them as
   stale until this succeeds).

Every run, including failures and "no changes", is recorded in ``data_update_runs``.
"""

import hashlib
import logging
import time
import traceback
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import Connection, Engine, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import Settings
from app.ingest.archive import inspect_archive, iter_match_bytes
from app.ingest.download import Downloader
from app.ingest.identity import load_register
from app.ingest.load import MatchLoader
from app.ingest.load import load_register as load_register_into_db
from app.ingest.parse import MatchParseError, parse_match
from app.ingest.pipeline import RunStats, Selection, discover, raw_paths, write_run_results
from app.ingest.sources import ARCHIVES, NAMES, PEOPLE, MatchFormat, SourceFile
from app.ingest.validate import Issue, validate_match
from app.models import DataUpdateRun, ImportRun, Match, SourceMatchChange
from app.services.similarity.build import build_all
from app.services.stats.reconcile import INTERNAL_CHECKS, SOURCE_CHECKS, reconcile

logger = logging.getLogger(__name__)

#: Advisory-lock key shared by every update and change-apply run ("CRIC").
LOCK_KEY = 0x43524943
#: Keep in sync with .github/workflows/cricsheet-update.yml (checked by a test).
SCHEDULE_CRON = "17 2 * * *"
SCHEDULE_DESCRIPTION = "daily at 02:17 UTC (GitHub Actions, when enabled)"
OK_STATUSES = ("succeeded", "no_changes", "completed_with_warnings")

Trigger = Literal["schedule", "manual"]


class UpdateBusy(Exception):
    """Another update holds the lock."""


class UpdateFailed(Exception):
    """A step failed; the import transaction (if any) was rolled back."""


class UpdateTimeout(UpdateFailed):
    """The run exceeded its time limit."""


class ChangeError(Exception):
    """A recorded source change cannot be applied or dismissed."""


@dataclass
class UpdateOptions:
    formats: list[MatchFormat]
    trigger: Trigger = "manual"
    date_from: date | None = None  # lower bound for new matches (default IMPORT_FROM_DATE)
    timeout_minutes: int = 60
    check_only: bool = False  # report what changed; download nothing into the database
    build_similarity: bool = True


@dataclass
class UpdateResult:
    run_id: int
    status: str
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    matches_new: int = 0
    matches_changed: int = 0
    matches_skipped: int = 0
    matches_rejected: int = 0
    deliveries_loaded: int = 0
    import_run_id: int | None = None
    reconciliation: dict[str, Any] | None = None
    similarity: dict[str, Any] | None = None
    formats_gained: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


# --- locking -------------------------------------------------------------------------------------


class _Lock:
    """Session-level advisory lock on a dedicated connection (released if the process dies)."""

    def __init__(self, engine: Engine) -> None:
        self.conn = engine.connect()
        acquired = self.conn.execute(select(func.pg_try_advisory_lock(LOCK_KEY))).scalar()
        self.conn.commit()
        if not acquired:
            self.conn.close()
            raise UpdateBusy("another Cricsheet update is running")

    def release(self) -> None:
        try:
            self.conn.execute(select(func.pg_advisory_unlock(LOCK_KEY)))
            self.conn.commit()
        finally:
            self.conn.close()


def lock_is_held(conn: Connection) -> bool:
    return bool(
        conn.execute(
            text(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND classid = 0 "
                "AND objid = :key AND objsubid = 1 AND granted"
            ),
            {"key": LOCK_KEY},
        ).scalar()
    )


# --- source versions -----------------------------------------------------------------------------


def processed_versions(conn: Connection) -> dict[str, dict[str, Any]]:
    """The newest version of each source file whose matches were fully processed."""
    rows = conn.execute(
        select(DataUpdateRun.sources)
        .where(DataUpdateRun.status.in_(OK_STATUSES), DataUpdateRun.sources.is_not(None))
        .order_by(DataUpdateRun.id.desc())
        .limit(200)
    ).scalars()
    versions: dict[str, dict[str, Any]] = {}
    for sources in rows:
        for key, info in (sources or {}).items():
            if key not in versions and info.get("processed"):
                versions[key] = info
    return versions


def _version_info(downloader: Downloader, source: SourceFile, status: str) -> dict[str, Any]:
    entry = downloader.read_manifest().get(source.key, {})
    return {
        "url": f"{downloader.base_url}/{source.path}",
        "status": status,
        "bytes": entry.get("bytes"),
        "sha256": entry.get("sha256"),
        "last_modified": entry.get("last_modified"),
        "etag": entry.get("etag"),
        "processed": False,
    }


def _check_licence(path: Path) -> None:
    """Cricsheet archives ship the ODC-By licence; refuse an archive that does not."""
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        if "LICENSE.txt" not in names or "README.txt" not in names:
            raise UpdateFailed(f"{path.name} has no LICENSE.txt/README.txt (unexpected source)")
        licence = archive.read("LICENSE.txt").decode("utf-8", errors="replace")
    if "Open Data Commons Attribution License" not in licence:
        raise UpdateFailed(f"{path.name} is not licensed under ODC-By (licence text changed)")


# --- match fingerprints (to describe changed source files) ---------------------------------------

_FINGERPRINT_MATCH = text(
    """
    SELECT m.start_date, m.end_date, m.venue_name, m.city, t1.name AS team1, t2.name AS team2,
           tw.name AS toss_winner, m.toss_decision, ow.name AS winner, m.outcome_result,
           m.outcome_by_runs, m.outcome_by_wickets, m.outcome_by_innings, m.outcome_method,
           m.overs_limit, m.balls_per_over, m.event_name, m.season
    FROM matches m
    LEFT JOIN teams t1 ON t1.id = m.team1_id LEFT JOIN teams t2 ON t2.id = m.team2_id
    LEFT JOIN teams tw ON tw.id = m.toss_winner_id LEFT JOIN teams ow ON ow.id = m.outcome_winner_id
    WHERE m.id = :mid
    """
)
_FINGERPRINT_INNINGS = text(
    """
    SELECT i.innings_number, bt.name AS batting_team, i.is_super_over, i.declared, i.forfeited,
           i.target_runs, i.penalty_runs_pre, i.penalty_runs_post,
           count(d.id) AS deliveries, coalesce(sum(d.runs_total), 0) AS runs,
           coalesce(sum(d.runs_batter), 0) AS runs_batters,
           (SELECT count(*) FROM wickets w JOIN deliveries d2 ON d2.id = w.delivery_id
             WHERE d2.innings_id = i.id) AS dismissals,
           md5(coalesce(string_agg(d.batter_id || '/' || d.bowler_id || '/' || d.runs_total,
                                   ',' ORDER BY d.sequence), '')) AS ball_by_ball
    FROM innings i JOIN teams bt ON bt.id = i.batting_team_id
    LEFT JOIN deliveries d ON d.innings_id = i.id
    WHERE i.match_id = :mid GROUP BY i.id, bt.name ORDER BY i.innings_number
    """
)
_FINGERPRINT_PLAYERS = text(
    """
    SELECT coalesce(array_agg(t.name || ':' || mp.person_id ORDER BY t.name, mp.person_id),
                    '{}')
    FROM match_players mp JOIN teams t ON t.id = mp.team_id WHERE mp.match_id = :mid
    """
)


def _jsonable(value: Any) -> Any:
    if isinstance(value, date | datetime):
        return value.isoformat()
    if hasattr(value, "is_finite"):  # Decimal
        return float(value)
    return value


def match_fingerprint(conn: Connection, match_id: int) -> dict[str, Any]:
    """What a statistics user can see of a match: result, teams, innings totals, the
    ball-by-ball sequence and the squads (file metadata such as ``meta.revision`` excluded)."""
    row = conn.execute(_FINGERPRINT_MATCH, {"mid": match_id}).mappings().one()
    innings = [
        {k: _jsonable(v) for k, v in r.items()}
        for r in conn.execute(_FINGERPRINT_INNINGS, {"mid": match_id}).mappings()
    ]
    players = conn.execute(_FINGERPRINT_PLAYERS, {"mid": match_id}).scalar() or []
    return {
        "match": {k: _jsonable(v) for k, v in row.items()},
        "innings": innings,
        "players": list(players),
    }


def describe_differences(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    diff: dict[str, Any] = {}
    for key in sorted(set(old["match"]) | set(new["match"])):
        if old["match"].get(key) != new["match"].get(key):
            diff[f"match.{key}"] = {"old": old["match"].get(key), "new": new["match"].get(key)}
    if len(old["innings"]) != len(new["innings"]):
        diff["innings.count"] = {"old": len(old["innings"]), "new": len(new["innings"])}
    for before, after in zip(old["innings"], new["innings"], strict=False):
        for key in after:
            if before.get(key) != after.get(key):
                label = f"innings{after['innings_number']}.{key}"
                diff[label] = {"old": before.get(key), "new": after.get(key)}
    removed = sorted(set(old["players"]) - set(new["players"]))
    added = sorted(set(new["players"]) - set(old["players"]))
    if removed or added:
        diff["players"] = {"removed": removed, "added": added}
    return diff


# --- the run ---------------------------------------------------------------------------------


@dataclass
class _Plan:
    """What a changed archive contains relative to the database."""

    new_ids: set[str] = field(default_factory=set)
    changed: dict[str, tuple[MatchFormat, str, bytes, str]] = field(default_factory=dict)
    unchanged: int = 0


class _Deadline:
    def __init__(self, minutes: int, clock: Callable[[], float]) -> None:
        self.clock = clock
        self.at = clock() + minutes * 60
        self.minutes = minutes

    def check(self, step: str) -> None:
        if self.clock() > self.at:
            raise UpdateTimeout(f"time limit of {self.minutes} minutes reached during {step}")


def run_update(
    engine: Engine,
    settings: Settings,
    options: UpdateOptions,
    *,
    downloader: Downloader | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> UpdateResult:
    """Run one update. Raises ``UpdateBusy`` if another run holds the lock; every other outcome
    (including failures) is recorded and returned."""
    lock = _Lock(engine)
    try:
        with engine.begin() as conn:
            # We hold the lock, so any run still marked "running" stopped without finishing.
            conn.execute(
                update(DataUpdateRun)
                .where(DataUpdateRun.status == "running")
                .values(
                    status="abandoned",
                    finished_at=func.now(),
                    error_message="The process stopped before finishing (found by a later run).",
                )
            )
            run_id = conn.execute(
                insert(DataUpdateRun)
                .values(trigger=options.trigger, formats=[str(f) for f in options.formats])
                .returning(DataUpdateRun.id)
            ).scalar_one()
        result = UpdateResult(run_id=run_id, status="running")
        try:
            _run(
                engine,
                settings,
                options,
                result,
                downloader,
                _Deadline(options.timeout_minutes, clock),
            )
        except Exception as exc:  # recorded, then reported by the caller
            result.status = "failed"
            result.error = f"{type(exc).__name__}: {exc}"[:2000]
            logger.error("Update run %s failed:\n%s", run_id, traceback.format_exc())
        _finish(engine, result)
        return result
    finally:
        lock.release()


def _run(
    engine: Engine,
    settings: Settings,
    options: UpdateOptions,
    result: UpdateResult,
    downloader: Downloader | None,
    deadline: _Deadline,
) -> None:
    downloader = downloader or Downloader(settings.data_raw_dir, settings.cricsheet_base_url)
    with engine.connect() as conn:
        known = processed_versions(conn)

    # 1. Which archives changed since the last processed version?
    changed_formats: list[MatchFormat] = []
    for fmt in options.formats:
        source = ARCHIVES[fmt]
        validators = {k: known.get(source.key, {}).get(k) for k in ("last_modified", "etag")}
        outcome = downloader.download(source, "update", validators=validators)
        if outcome.status == "failed":
            result.sources[source.key] = {"status": "failed", "message": outcome.message}
            raise UpdateFailed(f"download of {source.filename} failed: {outcome.message}")
        if outcome.status == "not_modified":
            info = {**known.get(source.key, {}), "status": "not_modified", "processed": True}
        else:
            info = _version_info(downloader, source, "downloaded")
            if info["sha256"] and info["sha256"] == known.get(source.key, {}).get("sha256"):
                info.update(status="unchanged", processed=True)
            else:
                _check_licence(downloader.directory / source.filename)
                info["status"] = "changed"
                changed_formats.append(fmt)
        result.sources[source.key] = info
        deadline.check("the source check")

    if not changed_formats:
        result.status = "no_changes"
        return
    if options.check_only:
        result.status = "completed_with_warnings"
        result.warnings.append(
            "check only: changed archives were not imported: "
            + ", ".join(ARCHIVES[f].filename for f in changed_formats)
        )
        return

    for source in (PEOPLE, NAMES):
        outcome = downloader.download(source, "update")
        if outcome.status == "failed":
            raise UpdateFailed(f"download of {source.filename} failed: {outcome.message}")
        result.sources[source.key] = {
            **_version_info(downloader, source, outcome.status),
            "processed": True,
        }

    # 2. Compare every match file of the changed archives with the database.
    plan = _plan(engine, downloader.directory, changed_formats, deadline)
    selection = Selection(
        formats=changed_formats,
        date_from=options.date_from if options.date_from is not None else settings.import_from_date,
        date_to=None,
    )

    # 3. Import new matches, reconcile and check them, all in one transaction.
    if plan.new_ids:
        _import_new(engine, settings, selection, plan, result, deadline)
    deadline.check("the import")

    # 4. Record changed source files of already-imported matches (never applied here).
    if plan.changed:
        result.matches_changed = _record_changes(engine, plan, result.run_id, deadline)
        if result.matches_changed:
            result.warnings.append(
                f"{result.matches_changed} imported match(es) changed at the source and await "
                "a decision (python -m app.ingest changes list)"
            )

    for fmt in changed_formats:
        result.sources[ARCHIVES[fmt].key]["processed"] = True

    # 5. Derived similarity features for formats that gained matches.
    if result.matches_new and options.build_similarity:
        try:
            built = build_all(engine, [MatchFormat(f) for f in result.formats_gained])
            result.similarity = {
                "built": [
                    {
                        "format": r.format,
                        "matches": r.matches,
                        "players": r.players,
                        "seconds": round(r.seconds, 1),
                    }
                    for r in built
                ]
            }
        except Exception as exc:  # statistics are already correct; similarity is reported stale
            result.similarity = {"error": f"{type(exc).__name__}: {exc}"[:500]}
            result.warnings.append("similarity features could not be rebuilt (reported as stale)")

    if result.warnings:
        result.status = "completed_with_warnings"
    elif result.matches_new == 0 and result.matches_changed == 0:
        # Cricsheet rebuilds its zips, so an archive can change without any match changing.
        result.status = "no_changes"
    else:
        result.status = "succeeded"


def _plan(
    engine: Engine, directory: Path, formats: list[MatchFormat], deadline: _Deadline
) -> _Plan:
    with engine.connect() as conn:
        existing = {
            r.source_match_id: r.content_sha256
            for r in conn.execute(select(Match.source_match_id, Match.content_sha256))
        }
    plan = _Plan()
    for fmt in formats:
        source = ARCHIVES[fmt]
        path = directory / source.filename
        inventory = inspect_archive(path)
        for member, raw in iter_match_bytes(path, inventory.match_members):
            match_id = member.removesuffix(".json")
            digest = hashlib.sha256(raw).hexdigest()
            stored = existing.get(match_id)
            if stored is None:
                plan.new_ids.add(match_id)
            elif stored != digest:
                plan.changed[match_id] = (fmt, member, raw, digest)
            else:
                plan.unchanged += 1
        deadline.check(f"hashing {source.filename}")
    logger.info(
        "Archives compared: %d new, %d changed, %d unchanged match files",
        len(plan.new_ids),
        len(plan.changed),
        plan.unchanged,
    )
    return plan


_NEW_PLAYERS_NOT_IN_REGISTER = text(
    """SELECT count(DISTINCT mp.person_id) FROM match_players mp
       JOIN people pe ON pe.id = mp.person_id
       WHERE mp.match_id = ANY(:mids) AND NOT pe.in_register"""
)
_SHARED_CRICINFO = text(
    """SELECT pi.external_id, array_agg(pi.person_id ORDER BY pi.person_id)
       FROM person_identifiers pi
       WHERE pi.source = 'cricinfo' AND pi.external_id IN (
           SELECT p2.external_id FROM person_identifiers p2
           JOIN match_players mp ON mp.person_id = p2.person_id
           WHERE p2.source = 'cricinfo' AND mp.match_id = ANY(:mids))
       GROUP BY pi.external_id HAVING count(DISTINCT pi.person_id) > 1"""
)


def _import_new(
    engine: Engine,
    settings: Settings,
    selection: Selection,
    plan: _Plan,
    result: UpdateResult,
    deadline: _Deadline,
) -> None:
    stats = RunStats("import", selection)
    paths = raw_paths(settings.data_raw_dir)
    register = load_register(paths["people"], paths["names"])
    with engine.connect() as conn, conn.begin() as transaction:
        conn.execute(text("SET LOCAL lock_timeout = '30s'"))
        import_run_id = conn.execute(
            insert(ImportRun)
            .values(
                source="cricsheet",
                dataset="automatic update: "
                + ", ".join(ARCHIVES[f].filename for f in selection.formats),
                command="import",
                formats=[str(f) for f in selection.formats],
                date_from=selection.date_from,
                date_to=None,
            )
            .returning(ImportRun.id)
        ).scalar_one()
        loaded = load_register_into_db(conn, register)
        stats.register.update(people_upserted=loaded.people, aliases=loaded.aliases)
        loader = MatchLoader(conn, import_run_id)
        new_source_ids: list[str] = []
        for candidate in discover(
            settings.data_raw_dir, selection, stats, register, plan.new_ids.__contains__
        ):
            deadline.check("loading new matches")
            match = candidate.match
            try:
                outcome = loader.load(match)
            except Exception as exc:  # this match's savepoint was rolled back
                logger.exception("Failed to load match %s", match.source_match_id)
                stats.rejected[str(match.format)] += 1
                stats.add_issue(
                    _issue("load_failed", f"{type(exc).__name__}: {exc}", match.source_match_id)
                )
                continue
            stats.loaded[outcome] += 1
            stats.deliveries_loaded += sum(len(i.deliveries) for i in match.innings)
            new_source_ids.append(match.source_match_id)
            if str(match.format) not in result.formats_gained:
                result.formats_gained.append(str(match.format))

        match_ids = list(
            conn.execute(
                select(Match.id).where(Match.source_match_id.in_(new_source_ids))
            ).scalars()
        )
        report = reconcile(conn, match_ids=match_ids)
        result.reconciliation = {
            "matches": report.matches,
            "innings": report.innings,
            "internal_failures": sum(
                report.checks[n].failed for n in INTERNAL_CHECKS if n in report.checks
            ),
            "source_discrepancies": report.source_discrepancies(),
            "checks": {
                n: {"checked": report.checks[n].checked, "failed": report.checks[n].failed}
                for n in (*INTERNAL_CHECKS, *SOURCE_CHECKS)
                if n in report.checks
            },
        }
        shared = conn.execute(_SHARED_CRICINFO, {"mids": match_ids}).all() if match_ids else []
        outside = (
            conn.execute(_NEW_PLAYERS_NOT_IN_REGISTER, {"mids": match_ids}).scalar()
            if match_ids
            else 0
        )
        result.reconciliation["identity"] = {
            "players_not_in_register": outside,
            "shared_cricinfo_ids": [list(r) for r in shared],
        }
        if not report.ok or shared:
            transaction.rollback()
            raise UpdateFailed(
                "checks of the new matches failed; nothing was imported "
                f"(internal reconciliation failures: {result.reconciliation['internal_failures']},"
                f" shared ESPNcricinfo IDs: {len(shared)})"
            )
        if outside:
            result.warnings.append(f"{outside} new player(s) are not in the Cricsheet register yet")
        if report.source_discrepancies():
            result.warnings.append("source discrepancies in new matches (reported, not changed)")
        rejected = sum(stats.rejected.values())
        if rejected:
            result.warnings.append(f"{rejected} new match file(s) failed validation (skipped)")
        status = "completed_with_errors" if rejected else "succeeded"
        write_run_results(conn, import_run_id, stats, status, None)
        transaction.commit()

    result.import_run_id = import_run_id
    result.matches_new = stats.loaded["inserted"]
    result.matches_rejected = sum(stats.rejected.values())
    result.matches_skipped = len(plan.new_ids) - result.matches_new - result.matches_rejected
    result.deliveries_loaded = stats.deliveries_loaded
    logger.info("Imported %d new matches (run %s)", result.matches_new, import_run_id)


def _issue(code: str, message: str, match_id: str | None) -> Issue:
    return Issue("error", code, message[:500], match_id)


def _record_changes(engine: Engine, plan: _Plan, run_id: int, deadline: _Deadline) -> int:
    """Measure and record each changed source file; returns how many await a decision."""
    pending = 0
    for source_match_id, (fmt, member, raw, digest) in sorted(plan.changed.items()):
        deadline.check("describing changed source files")
        source = ARCHIVES[fmt]
        with engine.connect() as conn:
            row = conn.execute(
                select(Match.id, Match.content_sha256, Match.format).where(
                    Match.source_match_id == source_match_id
                )
            ).one()
            conn.rollback()  # end the implicit read transaction before the probe
            differences: dict[str, Any]
            try:
                parsed = parse_match(raw, member, source.filename)
                errors = [
                    i.message for i in validate_match(parsed, fmt).issues if i.severity == "error"
                ]
                if errors:
                    differences = {"validation_errors": errors[:10]}
                else:
                    with conn.begin() as probe:  # always rolled back: nothing is changed
                        old = match_fingerprint(conn, row.id)
                        MatchLoader(conn, None).load(parsed, force=True)
                        new = match_fingerprint(conn, row.id)
                        probe.rollback()
                    differences = describe_differences(old, new)
            except MatchParseError as exc:
                differences = {"parse_error": exc.message}
            except Exception as exc:  # the probe failed; record it instead of failing the run
                conn.rollback()
                differences = {"load_error": f"{type(exc).__name__}: {exc}"[:500]}
            material = bool(differences)
            with conn.begin():
                # An older pending version of the same match is superseded by this one.
                conn.execute(
                    update(SourceMatchChange)
                    .where(
                        SourceMatchChange.source_match_id == source_match_id,
                        SourceMatchChange.status == "pending",
                        SourceMatchChange.new_sha256 != digest,
                    )
                    .values(status="superseded", decided_at=func.now(), decided_by="update")
                )
                stmt = pg_insert(SourceMatchChange).values(
                    source_match_id=source_match_id,
                    match_id=row.id,
                    format=row.format,
                    source_file=source.filename,
                    old_sha256=row.content_sha256,
                    new_sha256=digest,
                    material=material,
                    differences=differences or {"note": "only file metadata changed"},
                    detected_by_run_id=run_id,
                )
                status = conn.execute(
                    stmt.on_conflict_do_update(
                        constraint="uq_source_match_changes_version",
                        set_={"last_seen_at": func.now()},
                    ).returning(SourceMatchChange.status)
                ).scalar_one()
        if status == "pending":
            pending += 1
    return pending


def _finish(engine: Engine, result: UpdateResult) -> None:
    summary = {
        "warnings": result.warnings,
        "error": result.error,
        "matches": {
            "new": result.matches_new,
            "changed_pending": result.matches_changed,
            "skipped": result.matches_skipped,
            "rejected": result.matches_rejected,
        },
    }
    with engine.begin() as conn:
        conn.execute(
            update(DataUpdateRun)
            .where(DataUpdateRun.id == result.run_id)
            .values(
                status=result.status,
                finished_at=func.now(),
                sources=result.sources,
                matches_new=result.matches_new,
                matches_changed=result.matches_changed,
                matches_skipped=max(result.matches_skipped, 0),
                matches_rejected=result.matches_rejected,
                deliveries_loaded=result.deliveries_loaded,
                import_run_id=result.import_run_id,
                reconciliation=result.reconciliation,
                similarity=result.similarity,
                error_message=result.error,
                summary=summary,
            )
        )


# --- administration: status and source changes --------------------------------------------


def next_scheduled_check(now: datetime | None = None) -> datetime:
    """Next time the daily workflow is due (``SCHEDULE_CRON`` = minute 17, hour 2, UTC)."""
    now = now or datetime.now(UTC)
    minute, hour = (int(x) for x in SCHEDULE_CRON.split()[:2])
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return due if due > now else due + timedelta(days=1)


def update_status(engine: Engine) -> dict[str, Any]:
    columns = (
        DataUpdateRun.id,
        DataUpdateRun.trigger,
        DataUpdateRun.status,
        DataUpdateRun.started_at,
        DataUpdateRun.finished_at,
        DataUpdateRun.matches_new,
        DataUpdateRun.matches_changed,
        DataUpdateRun.matches_rejected,
        DataUpdateRun.error_message,
        DataUpdateRun.reconciliation,
    )
    with engine.connect() as conn:
        last = conn.execute(select(*columns).order_by(DataUpdateRun.id.desc()).limit(1)).first()
        success = conn.execute(
            select(*columns)
            .where(DataUpdateRun.status.in_(OK_STATUSES))
            .order_by(DataUpdateRun.id.desc())
            .limit(1)
        ).first()
        last_import = conn.execute(
            select(*columns)
            .where(DataUpdateRun.matches_new > 0, DataUpdateRun.status.in_(OK_STATUSES))
            .order_by(DataUpdateRun.id.desc())
            .limit(1)
        ).first()
        failures = conn.execute(
            select(*columns)
            .where(DataUpdateRun.status.in_(("failed", "abandoned")))
            .order_by(DataUpdateRun.id.desc())
            .limit(5)
        ).all()
        added_30_days = conn.execute(
            select(func.coalesce(func.sum(DataUpdateRun.matches_new), 0)).where(
                DataUpdateRun.started_at >= func.now() - timedelta(days=30)
            )
        ).scalar()
        pending = conn.execute(
            select(func.count()).where(SourceMatchChange.status == "pending")
        ).scalar()
        running = lock_is_held(conn)
        versions = processed_versions(conn)
    return {
        "running": running,
        "last_attempt": dict(last._mapping) if last else None,
        "last_success": dict(success._mapping) if success else None,
        "last_import": dict(last_import._mapping) if last_import else None,
        "recent_failures": [dict(r._mapping) for r in failures],
        "matches_added_last_30_days": int(added_30_days or 0),
        "pending_source_changes": int(pending or 0),
        "next_scheduled_check": next_scheduled_check().isoformat(timespec="minutes"),
        "schedule": SCHEDULE_DESCRIPTION,
        "source_versions": {
            k: {f: v.get(f) for f in ("sha256", "last_modified", "bytes")}
            for k, v in sorted(versions.items())
        },
    }


def list_changes(engine: Engine, include_decided: bool = False) -> list[dict[str, Any]]:
    stmt = select(SourceMatchChange.__table__).order_by(SourceMatchChange.id)
    if not include_decided:
        stmt = stmt.where(SourceMatchChange.status == "pending")
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(stmt).mappings()]


def _pending_change(conn: Connection, change_id: int):
    row = (
        conn.execute(select(SourceMatchChange.__table__).where(SourceMatchChange.id == change_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ChangeError(f"source change {change_id} does not exist")
    if row["status"] != "pending":
        raise ChangeError(f"source change {change_id} is already {row['status']}")
    return row


def dismiss_change(engine: Engine, change_id: int, decided_by: str, note: str | None) -> None:
    """Keep the imported version. The same file version will not be reported again."""
    with engine.begin() as conn:
        _pending_change(conn, change_id)
        conn.execute(
            update(SourceMatchChange)
            .where(SourceMatchChange.id == change_id)
            .values(
                status="dismissed",
                decided_at=func.now(),
                decided_by=decided_by[:80],
                decision_note=note,
            )
        )


def apply_change(
    engine: Engine,
    settings: Settings,
    change_id: int,
    decided_by: str,
    note: str | None,
    *,
    downloader: Downloader | None = None,
) -> dict[str, Any]:
    """Re-import one changed match from the current archive, in one transaction that is
    committed only if the match still reconciles. The archive must still contain exactly the
    recorded version (otherwise run ``update`` again to record the newer one)."""
    lock = _Lock(engine)
    try:
        with engine.connect() as conn:
            change = _pending_change(conn, change_id)
        fmt = MatchFormat(change["format"])
        source = ARCHIVES[fmt]
        downloader = downloader or Downloader(settings.data_raw_dir, settings.cricsheet_base_url)
        outcome = downloader.download(source, "update")
        if outcome.status == "failed":
            raise ChangeError(f"download of {source.filename} failed: {outcome.message}")
        path = downloader.directory / source.filename
        member = f"{change['source_match_id']}.json"
        if member not in inspect_archive(path).match_members:
            raise ChangeError(f"{source.filename} no longer contains {member}")
        [(_, raw)] = list(iter_match_bytes(path, [member]))
        if hashlib.sha256(raw).hexdigest() != change["new_sha256"]:
            raise ChangeError(
                "the archive no longer contains the recorded version; run the update again"
            )
        parsed = parse_match(raw, member, source.filename)
        if validate_match(parsed, fmt).has_errors:
            raise ChangeError("the new version fails validation; it cannot be applied")
        with engine.connect() as conn, conn.begin() as transaction:
            run_id = conn.execute(
                insert(ImportRun)
                .values(
                    source="cricsheet",
                    dataset=f"source change {change_id}: {source.filename}:{member}",
                    command="import",
                    formats=[str(fmt)],
                    status="succeeded",
                    finished_at=func.now(),
                    matches_selected=1,
                    matches_updated=1,
                    deliveries_loaded=sum(len(i.deliveries) for i in parsed.innings),
                )
                .returning(ImportRun.id)
            ).scalar_one()
            if MatchLoader(conn, run_id).load(parsed) != "updated":
                raise ChangeError("the match was not updated (already at this version?)")
            report = reconcile(conn, match_ids=[change["match_id"]])
            if not report.ok:
                transaction.rollback()
                raise ChangeError("the new version does not reconcile; nothing was changed")
            conn.execute(
                update(SourceMatchChange)
                .where(SourceMatchChange.id == change_id)
                .values(
                    status="applied",
                    decided_at=func.now(),
                    decided_by=decided_by[:80],
                    decision_note=note,
                    applied_import_run_id=run_id,
                )
            )
            transaction.commit()
    finally:
        lock.release()
    similarity: dict[str, Any]
    try:
        built = build_all(engine, [fmt])
        similarity = {"built": [r.format for r in built]}
    except Exception as exc:
        similarity = {"error": f"{type(exc).__name__}: {exc}"[:500]}
    return {"import_run_id": run_id, "match_id": change["match_id"], "similarity": similarity}


__all__ = [
    "SCHEDULE_CRON",
    "ChangeError",
    "UpdateBusy",
    "UpdateOptions",
    "UpdateResult",
    "apply_change",
    "dismiss_change",
    "list_changes",
    "match_fingerprint",
    "run_update",
    "update_status",
]
