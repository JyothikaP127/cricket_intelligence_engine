"""Orchestrates discovery, selection, validation and loading, with run bookkeeping.

Selection order for every archive member:
1. member names must be ``<digits>.json`` (anything else is never opened);
2. the archive README index gives each match's start date, so out-of-range matches are skipped
   without parsing (the JSON date is still re-checked for every selected match);
3. JSON is parsed and classified (men's international Test / ODI / T20I only);
4. the match is validated; matches with errors are rejected, warnings are kept and reported.
"""

import logging
import re
import traceback
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import Connection, Engine, func, insert, select, update

from app.ingest.archive import ArchiveError, inspect_archive, iter_match_bytes
from app.ingest.identity import Register, load_register
from app.ingest.load import MatchLoader
from app.ingest.load import load_register as load_register_into_db
from app.ingest.parse import MatchParseError, ParsedMatch, parse_match
from app.ingest.sources import ARCHIVES, NAMES, PEOPLE, RAW_SUBDIR, MatchFormat
from app.ingest.validate import Issue, validate_match
from app.models import ImportIssue, ImportRun

logger = logging.getLogger(__name__)

README_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}) - \S+ - \S+ - \S+ - (\d+) - ")
README_WITHHELD = re.compile(r"A further (\d+) matches have been withheld", re.S)
MAX_ISSUE_ROWS_PER_CODE = 500  # per run; totals are always counted in full


@dataclass
class Selection:
    formats: list[MatchFormat]
    date_from: date | None
    date_to: date | None

    def contains(self, day: date) -> bool:
        return (self.date_from is None or day >= self.date_from) and (
            self.date_to is None or day <= self.date_to
        )

    def describe(self) -> str:
        lo = self.date_from.isoformat() if self.date_from else "earliest available"
        hi = self.date_to.isoformat() if self.date_to else "latest available"
        return f"{', '.join(map(str, self.formats))} from {lo} to {hi}"


@dataclass
class RunStats:
    command: str
    selection: Selection
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    finished_at: str | None = None
    files: dict[str, dict[str, Any]] = field(default_factory=dict)
    discovered: Counter = field(default_factory=Counter)  # by format
    skipped_out_of_range: Counter = field(default_factory=Counter)
    excluded: Counter = field(default_factory=Counter)  # by reason
    duplicates: list[str] = field(default_factory=list)
    selected: Counter = field(default_factory=Counter)
    rejected: Counter = field(default_factory=Counter)
    loaded: Counter = field(default_factory=Counter)  # inserted / updated / unchanged
    by_format_year: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    coverage: dict[str, list[str]] = field(default_factory=dict)  # format -> [min, max]
    deliveries_selected: int = 0
    deliveries_loaded: int = 0
    missing_optional: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    issue_counts: Counter = field(default_factory=Counter)  # (severity, code)
    issues: list[Issue] = field(default_factory=list)
    withheld_by_archive: dict[str, int] = field(default_factory=dict)
    register: dict[str, int] = field(default_factory=dict)

    def add_issue(self, issue: Issue) -> None:
        self.issue_counts[(issue.severity, issue.code)] += 1
        if self.issue_counts[(issue.severity, issue.code)] <= MAX_ISSUE_ROWS_PER_CODE:
            self.issues.append(issue)

    def note_selected(self, match: ParsedMatch) -> None:
        fmt = str(match.format)
        self.selected[fmt] += 1
        self.by_format_year[fmt][str(match.start_date.year)] += 1
        self.deliveries_selected += sum(len(i.deliveries) for i in match.innings)
        lo, hi = self.coverage.get(fmt, [None, None])
        start = match.start_date.isoformat()
        self.coverage[fmt] = [min(filter(None, [lo, start])), max(filter(None, [hi, start]))]

    def as_dict(self) -> dict[str, Any]:
        return {
            "command": self.command,
            "selection": {
                "formats": [str(f) for f in self.selection.formats],
                "date_from": self.selection.date_from.isoformat()
                if self.selection.date_from
                else None,
                "date_to": self.selection.date_to.isoformat() if self.selection.date_to else None,
                "description": self.selection.describe(),
                "date_rule": "match start date (info.dates[0]) within the range, inclusive",
            },
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "files": self.files,
            "matches": {
                "discovered": dict(self.discovered),
                "skipped_out_of_date_range": dict(self.skipped_out_of_range),
                "excluded": dict(self.excluded),
                "duplicate_source_ids": self.duplicates,
                "selected": dict(self.selected),
                "rejected": dict(self.rejected),
                "loaded": dict(self.loaded),
                "selected_by_format_and_year": {
                    k: dict(sorted(v.items())) for k, v in self.by_format_year.items()
                },
                "coverage_start_dates": self.coverage,
            },
            "deliveries": {"selected": self.deliveries_selected, "loaded": self.deliveries_loaded},
            "missing_optional_metadata": {k: dict(v) for k, v in self.missing_optional.items()},
            "issue_counts": [
                {"severity": s, "code": c, "count": n}
                for (s, c), n in sorted(self.issue_counts.items(), key=lambda x: (x[0][0], -x[1]))
            ],
            "withheld_by_archive_readme": self.withheld_by_archive,
            "register": self.register,
        }


def parse_readme(text: str) -> tuple[dict[str, date], int | None]:
    index = {}
    for line in text.splitlines():
        if m := README_LINE.match(line):
            index[m.group(2)] = date.fromisoformat(m.group(1))
    withheld = README_WITHHELD.search(text)
    return index, int(withheld.group(1)) if withheld else None


@dataclass
class Candidate:
    match: ParsedMatch
    archive_format: MatchFormat


def raw_paths(raw_dir: Path) -> dict[str, Path]:
    base = raw_dir / RAW_SUBDIR
    paths = {str(f): base / ARCHIVES[f].filename for f in MatchFormat}
    paths.update(people=base / PEOPLE.filename, names=base / NAMES.filename)
    return paths


def _suggest_candidates(issues: list[Issue], register: Register | None) -> None:
    """Attach register candidates to unmapped-name issues (reported only, never applied)."""
    if register is None:
        return
    for issue in issues:
        if issue.code.startswith("unmapped") and issue.context and "name" in issue.context:
            issue.context["register_candidates"] = register.candidates_for(issue.context["name"])[
                :5
            ]


def discover(
    raw_dir: Path,
    selection: Selection,
    stats: RunStats,
    register: Register | None = None,
    member_filter: Callable[[str], bool] | None = None,
) -> Iterator[Candidate]:
    """Yield validated, selected matches (rejected ones are recorded in ``stats``).

    ``member_filter(source_match_id)`` restricts which archive members are read at all (the
    automatic update passes the IDs that are not imported yet)."""
    seen: set[str] = set()
    for fmt in selection.formats:
        source = ARCHIVES[fmt]
        path = raw_dir / RAW_SUBDIR / source.filename
        file_info: dict[str, Any] = {"path": str(path), "status": "missing"}
        stats.files[source.filename] = file_info
        if not path.exists():
            stats.add_issue(
                Issue(
                    "error",
                    "archive_missing",
                    f"{source.filename} not found; run the download command",
                    source_file=source.filename,
                )
            )
            continue
        try:
            inventory = inspect_archive(path)
        except ArchiveError as exc:
            file_info["status"] = "rejected"
            stats.add_issue(
                Issue("error", "archive_invalid", str(exc), source_file=source.filename)
            )
            continue
        file_info.update(
            status="validated",
            match_files=len(inventory.match_members),
            unexpected_members=inventory.unexpected_members,
        )
        readme_index: dict[str, date] = {}
        if inventory.has_readme:
            with zipfile.ZipFile(path) as archive:
                text = archive.read("README.txt").decode("utf-8", errors="replace")
            readme_index, withheld = parse_readme(text)
            if withheld is not None:
                stats.withheld_by_archive[source.filename] = withheld
        stats.discovered[str(fmt)] += len(inventory.match_members)

        to_read = []
        for member in inventory.match_members:
            match_id = member.removesuffix(".json")
            if match_id in seen:
                stats.duplicates.append(match_id)
                stats.add_issue(
                    Issue(
                        "warning",
                        "duplicate_source_id",
                        f"match {match_id} appears in more than one archive",
                        match_id,
                        source.filename,
                    )
                )
                continue
            seen.add(match_id)
            if member_filter is not None and not member_filter(match_id):
                continue
            indexed = readme_index.get(match_id)
            if indexed is not None and not selection.contains(indexed):
                stats.skipped_out_of_range[str(fmt)] += 1
                continue
            to_read.append(member)

        for member, raw in iter_match_bytes(path, to_read):
            match_id = member.removesuffix(".json")
            file_label = f"{source.filename}:{member}"
            try:
                match = parse_match(raw, member, source.filename)
            except MatchParseError as exc:
                stats.rejected[str(fmt)] += 1
                stats.add_issue(Issue("error", exc.code, exc.message, match_id, file_label))
                continue
            if match.format is None:
                stats.excluded[match.excluded_reason] += 1
                continue
            if not selection.contains(match.start_date):
                stats.skipped_out_of_range[str(fmt)] += 1
                if match_id in readme_index:
                    stats.add_issue(
                        Issue(
                            "warning",
                            "readme_date_mismatch",
                            "README index date differs from info.dates[0]",
                            match_id,
                            file_label,
                        )
                    )
                continue
            if match.format not in selection.formats:
                stats.excluded[f"format_{match.format}_not_selected"] += 1
                continue

            result = validate_match(match, fmt)
            _suggest_candidates(result.issues, register)
            for name in result.missing_optional:
                stats.missing_optional[str(match.format)][name] += 1
            for issue in result.issues:
                stats.add_issue(issue)
            if result.has_errors:
                stats.rejected[str(match.format)] += 1
                continue
            stats.note_selected(match)
            yield Candidate(match, fmt)


def _register(paths: dict[str, Path], stats: RunStats) -> Register | None:
    for key in ("people", "names"):
        if not paths[key].exists():
            stats.add_issue(
                Issue(
                    "error",
                    "register_missing",
                    f"{paths[key].name} not found; run the download command",
                    source_file=paths[key].name,
                )
            )
            return None
    register = load_register(paths["people"], paths["names"])
    stats.register = {
        "people_csv_rows": len(register.people),
        "names_csv_variants": len(register.variants),
        "invalid_rows": len(register.invalid_rows),
    }
    for row in register.invalid_rows[:50]:
        stats.add_issue(Issue("warning", "register_row_invalid", row, source_file="register"))
    return register


def run_validate(raw_dir: Path, selection: Selection) -> RunStats:
    """Validate archives and selected matches without touching the database."""
    stats = RunStats("validate", selection)
    register = _register(raw_paths(raw_dir), stats)
    for _ in discover(raw_dir, selection, stats, register):
        pass
    stats.finished_at = datetime.now(UTC).isoformat(timespec="seconds")
    return stats


def run_import(
    engine: Engine, raw_dir: Path, selection: Selection, *, force: bool = False
) -> tuple[int, RunStats]:
    """Import selected matches. Returns ``(import_run_id, stats)``; the run row is always
    finalised (``failed`` with an error summary if an unexpected exception escapes)."""
    stats = RunStats("import", selection)
    with engine.begin() as conn:
        run_id = conn.execute(
            insert(ImportRun)
            .values(
                source="cricsheet",
                dataset=", ".join(ARCHIVES[f].filename for f in selection.formats),
                command="import",
                formats=[str(f) for f in selection.formats],
                date_from=selection.date_from,
                date_to=selection.date_to,
            )
            .returning(ImportRun.id)
        ).scalar_one()

    status: Literal["succeeded", "completed_with_errors", "failed"] = "failed"
    error_message: str | None = None
    try:
        register = _register(raw_paths(raw_dir), stats)
        if register is None:
            raise RuntimeError("register files are missing; run the download command first")
        result = load_register_into_db(engine, register)
        stats.register.update(
            people_upserted=result.people,
            aliases=result.aliases,
            external_identifiers=result.identifiers,
        )

        loader = MatchLoader(engine, run_id)
        for number, candidate in enumerate(discover(raw_dir, selection, stats, register), start=1):
            match = candidate.match
            try:
                outcome = loader.load(match, force=force)
            except Exception as exc:  # one bad match must not stop (or corrupt) the run
                logger.exception("Failed to load match %s", match.source_match_id)
                stats.rejected[str(match.format)] += 1
                stats.add_issue(
                    Issue(
                        "error",
                        "load_failed",
                        f"{type(exc).__name__}: {exc}"[:500],
                        match.source_match_id,
                        match.source_archive,
                    )
                )
                continue
            stats.loaded[outcome] += 1
            if outcome != "unchanged":
                stats.deliveries_loaded += sum(len(i.deliveries) for i in match.innings)
            if number % 250 == 0:
                logger.info("... %d matches processed", number)
        has_errors = any(s == "error" for (s, _c) in stats.issue_counts)
        status = (
            "completed_with_errors" if has_errors or sum(stats.rejected.values()) else "succeeded"
        )
    except Exception as exc:
        error_message = f"{type(exc).__name__}: {exc}"[:1000]
        logger.error("Import run %s failed:\n%s", run_id, traceback.format_exc())
        raise
    finally:
        stats.finished_at = datetime.now(UTC).isoformat(timespec="seconds")
        _finalise_run(engine, run_id, stats, status, error_message)
    return run_id, stats


def _finalise_run(
    engine: Engine, run_id: int, stats: RunStats, status: str, error: str | None
) -> None:
    with engine.begin() as conn:
        write_run_results(conn, run_id, stats, status, error)


def write_run_results(
    conn: Connection, run_id: int, stats: RunStats, status: str, error: str | None
) -> None:
    """Store a run's issues and counters on its ``import_runs`` row (caller's transaction)."""
    if stats.issues:
        conn.execute(
            insert(ImportIssue),
            [
                {
                    "import_run_id": run_id,
                    "severity": i.severity,
                    "code": i.code,
                    "source_file": i.source_file,
                    "source_match_id": i.source_match_id,
                    "message": i.message,
                    "context": i.context,
                }
                for i in stats.issues
            ],
        )
    conn.execute(
        update(ImportRun)
        .where(ImportRun.id == run_id)
        .values(
            status=status,
            finished_at=func.now(),
            error_message=error,
            files_processed=sum(1 for f in stats.files.values() if f["status"] == "validated"),
            files_skipped=sum(1 for f in stats.files.values() if f["status"] != "validated"),
            matches_discovered=sum(stats.discovered.values()),
            matches_selected=sum(stats.selected.values()),
            matches_inserted=stats.loaded["inserted"],
            matches_updated=stats.loaded["updated"],
            matches_unchanged=stats.loaded["unchanged"],
            matches_rejected=sum(stats.rejected.values()),
            deliveries_loaded=stats.deliveries_loaded,
            summary=stats.as_dict(),
        )
    )


def latest_run_id(engine: Engine) -> int | None:
    with engine.connect() as conn:
        return conn.execute(
            select(func.max(ImportRun.id)).where(ImportRun.command == "import")
        ).scalar()
