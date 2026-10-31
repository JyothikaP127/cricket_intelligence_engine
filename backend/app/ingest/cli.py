"""Command-line interface: ``python -m app.ingest <command>`` (run from ``backend/``).

download  Fetch Cricsheet archives and register files into DATA_RAW_DIR/cricsheet
validate  Check archives and selected matches without touching the database
import    Load selected matches into the database (idempotent)
report    Regenerate the data-quality report for an import run
update    Check Cricsheet for changed archives and import new matches (scheduled daily)
status    Show the automatic update history and what needs attention
changes   List, apply or dismiss Cricsheet changes to matches that are already imported

Exit codes: 0 success, 1 failure, 2 usage/configuration error, 3 another update is running.
"""

import argparse
import logging
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, pool, select, update

from app.core.config import BACKEND_DIR, Settings, get_settings
from app.ingest.download import Downloader
from app.ingest.formats import parse_formats
from app.ingest.pipeline import Selection, latest_run_id, run_import, run_validate
from app.ingest.report import build_report, database_checks, write_report
from app.ingest.sources import ATTRIBUTION, RAW_SUBDIR, sources_for
from app.ingest.update import (
    ChangeError,
    UpdateBusy,
    UpdateOptions,
    apply_change,
    dismiss_change,
    list_changes,
    run_update,
    update_status,
)
from app.models import ImportIssue, ImportRun

EXIT_BUSY = 3

logger = logging.getLogger("app.ingest")


class CliError(Exception):
    pass


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a YYYY-MM-DD date") from None


def _add_selection_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--formats",
        action="append",
        metavar="LIST",
        help="comma-separated: test, odi, t20i, ipl (default: all four)",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--from",
        dest="date_from",
        type=_iso_date,
        metavar="YYYY-MM-DD",
        help="earliest match start date (default: IMPORT_FROM_DATE, 2000-01-01)",
    )
    group.add_argument(
        "--all-dates",
        action="store_true",
        help="no lower date bound (import the full available history)",
    )
    parser.add_argument(
        "--to",
        dest="date_to",
        type=_iso_date,
        metavar="YYYY-MM-DD",
        help="latest match start date (default: no upper bound)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.ingest",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    download = sub.add_parser("download", help="download archives and register files")
    download.add_argument("--formats", action="append", metavar="LIST")
    mode = download.add_mutually_exclusive_group()
    mode.add_argument(
        "--update",
        action="store_true",
        help="re-check the server and download only if a newer file exists",
    )
    mode.add_argument("--force", action="store_true", help="always download again")

    _add_selection_args(sub.add_parser("validate", help="validate without the database"))
    imp = sub.add_parser("import", help="import into the database")
    _add_selection_args(imp)
    imp.add_argument(
        "--force-reload",
        action="store_true",
        help="reload matches even if their file content is unchanged",
    )

    report = sub.add_parser("report", help="regenerate the report for an import run")
    report.add_argument("--run-id", type=int, help="import run ID (default: latest)")

    upd = sub.add_parser("update", help="check Cricsheet and import new matches")
    upd.add_argument("--formats", action="append", metavar="LIST")
    upd.add_argument(
        "--trigger",
        choices=["manual", "schedule"],
        default="manual",
        help="recorded with the run (the scheduled workflow passes 'schedule')",
    )
    upd.add_argument("--timeout-minutes", type=int, default=60, metavar="N")
    upd.add_argument(
        "--check-only", action="store_true", help="report changed archives; import nothing"
    )
    upd.add_argument(
        "--skip-similarity",
        action="store_true",
        help="do not rebuild similarity features afterwards (they are then reported as stale)",
    )

    sub.add_parser("status", help="show the automatic update status")

    changes = sub.add_parser("changes", help="Cricsheet changes to imported matches")
    actions = changes.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="list changes awaiting a decision")
    listing.add_argument("--all", action="store_true", help="include decided changes")
    for name, text in (
        ("apply", "re-import the match from the new source file"),
        ("dismiss", "keep the imported version"),
    ):
        action = actions.add_parser(name, help=text)
        action.add_argument("change_id", type=int)
        action.add_argument("--by", required=True, help="who decided (recorded)")
        action.add_argument("--note", help="why (recorded)")
    return parser


def _when(value) -> str:
    return value.isoformat(timespec="seconds") if hasattr(value, "isoformat") else str(value)


def _print_status(status: dict) -> None:
    print(f"Schedule: {status['schedule']}; next check {status['next_scheduled_check']}")
    print(f"Running now: {'yes' if status['running'] else 'no'}")
    for label, key in (
        ("Last attempt", "last_attempt"),
        ("Last success", "last_success"),
        ("Last import", "last_import"),
    ):
        run = status[key]
        if run is None:
            print(f"{label}: none")
            continue
        print(
            f"{label}: run #{run['id']} ({run['trigger']}) {run['status']} at "
            f"{_when(run['started_at'])}; new matches {run['matches_new']}, changed "
            f"{run['matches_changed']}, rejected {run['matches_rejected']}"
        )
        rec = run.get("reconciliation")
        if rec:
            print(
                f"  Reconciliation of new matches: {rec['matches']} matches, "
                f"internal failures {rec['internal_failures']}, source discrepancies "
                f"{len(rec.get('source_discrepancies', []))}"
            )
    print(f"Matches added in the last 30 days: {status['matches_added_last_30_days']}")
    print(f"Source changes awaiting a decision: {status['pending_source_changes']}")
    for run in status["recent_failures"]:
        print(f"Recent failure: run #{run['id']} {run['status']}: {run['error_message']}")
    for key, version in status["source_versions"].items():
        print(
            f"  {key:<7} {version.get('last_modified')}  sha256 {str(version.get('sha256'))[:12]}"
        )


def _selection(args: argparse.Namespace, settings: Settings) -> Selection:
    date_from = None if args.all_dates else (args.date_from or settings.import_from_date)
    if date_from and args.date_to and args.date_to < date_from:
        raise CliError("--to must not be earlier than --from")
    try:
        formats = parse_formats(args.formats)
    except ValueError as exc:
        raise CliError(str(exc)) from None
    return Selection(formats=formats, date_from=date_from, date_to=args.date_to)


def _engine(settings: Settings) -> Engine:
    if settings.database_url is None:
        raise CliError("DATABASE_URL is not set")
    engine = create_engine(settings.database_url.get_secret_value(), poolclass=pool.NullPool)
    head = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini"))).get_current_head()
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    if current != head:
        raise CliError(
            f"database is at migration {current}, expected {head}; "
            "run `python -m alembic upgrade head` first"
        )
    return engine


def _print_summary(summary: dict) -> None:
    m = summary["matches"]
    print(f"Selection: {summary['selection']['description']}")
    print(f"{'Format':<6} {'found':>7} {'out of range':>13} {'selected':>9} {'rejected':>9}")
    for f in sorted(set(m["discovered"]) | set(m["selected"])):
        print(
            f"{f:<6} {m['discovered'].get(f, 0):>7} {m['skipped_out_of_date_range'].get(f, 0):>13}"
            f" {m['selected'].get(f, 0):>9} {m['rejected'].get(f, 0):>9}"
        )
    if m.get("loaded"):
        print("Loaded:", ", ".join(f"{k}={v}" for k, v in sorted(m["loaded"].items())))
    print(
        f"Deliveries selected: {summary['deliveries']['selected']}, "
        f"loaded: {summary['deliveries']['loaded']}"
    )
    errors = sum(i["count"] for i in summary["issue_counts"] if i["severity"] == "error")
    warnings = sum(i["count"] for i in summary["issue_counts"] if i["severity"] == "warning")
    print(f"Validation findings: {errors} errors, {warnings} warnings")


def _report_for_run(engine: Engine, settings: Settings, run_id: int) -> tuple[Path, Path]:
    with engine.connect() as conn:
        row = (
            conn.execute(select(ImportRun.__table__).where(ImportRun.id == run_id))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise CliError(f"import run {run_id} does not exist")
        run = dict(row)
        issues = (
            conn.execute(
                select(
                    ImportIssue.severity,
                    ImportIssue.code,
                    ImportIssue.source_match_id,
                    ImportIssue.message,
                )
                .where(ImportIssue.import_run_id == run_id)
                .order_by(ImportIssue.severity, ImportIssue.id)
                .limit(100)
            )
            .mappings()
            .all()
        )
    if not run.get("summary"):
        raise CliError(f"import run {run_id} has no summary (it may still be running)")
    run_meta = {
        k: (v.isoformat() if hasattr(v, "isoformat") else v)
        for k, v in run.items()
        if k in ("id", "status", "started_at", "finished_at", "error_message")
    }
    report = build_report(
        run["summary"],
        run=run_meta,
        database=database_checks(engine),
        manifest=Downloader(settings.data_raw_dir, settings.cricsheet_base_url).read_manifest(),
        issues_sample=[dict(i) for i in issues],
    )
    paths = write_report(report, settings.data_processed_dir, f"import_run_{run_id}")
    with engine.begin() as conn:
        conn.execute(
            update(ImportRun).where(ImportRun.id == run_id).values(report_path=str(paths[1]))
        )
    return paths


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    settings = get_settings()
    try:
        if args.command == "download":
            downloader = Downloader(settings.data_raw_dir, settings.cricsheet_base_url)
            mode = "force" if args.force else "update" if args.update else "missing"
            results = downloader.download_all(sources_for(parse_formats(args.formats)), mode)
            for r in results:
                print(f"{r.filename:<22} {r.status:<14} {r.message}")
            print(f"Files are in {downloader.directory}")
            return 1 if any(r.status == "failed" for r in results) else 0

        if args.command == "validate":
            stats = run_validate(settings.data_raw_dir, _selection(args, settings))
            summary = stats.as_dict()
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            report = build_report(
                summary,
                manifest=Downloader(
                    settings.data_raw_dir, settings.cricsheet_base_url
                ).read_manifest(),
                issues_sample=[vars(i) for i in stats.issues[:100]],
            )
            _, md = write_report(report, settings.data_processed_dir, f"validate_{stamp}")
            _print_summary(summary)
            print(f"Report: {md}")
            return 0

        if args.command == "import":
            selection = _selection(args, settings)
            engine = _engine(settings)
            print(f"Importing {selection.describe()} from {settings.data_raw_dir / RAW_SUBDIR}")
            run_id, stats = run_import(
                engine, settings.data_raw_dir, selection, force=args.force_reload
            )
            _print_summary(stats.as_dict())
            _, md = _report_for_run(engine, settings, run_id)
            print(f"Import run #{run_id} finished. Report: {md}")
            print(ATTRIBUTION)
            return 0

        if args.command == "update":
            engine = _engine(settings)
            options = UpdateOptions(
                formats=parse_formats(args.formats),
                trigger=args.trigger,
                timeout_minutes=args.timeout_minutes,
                check_only=args.check_only,
                build_similarity=not args.skip_similarity,
            )
            try:
                result = run_update(engine, settings, options)
            except UpdateBusy as exc:
                print(f"error: {exc}; try again later", file=sys.stderr)
                return EXIT_BUSY
            print(f"Update run #{result.run_id}: {result.status}")
            for key, info in result.sources.items():
                print(f"  {key:<7} {info.get('status')}")
            print(
                f"New matches imported: {result.matches_new}; changed at source (held): "
                f"{result.matches_changed}; rejected: {result.matches_rejected}; "
                f"skipped: {max(result.matches_skipped, 0)}"
            )
            for warning in result.warnings:
                print(f"warning: {warning}")
            if result.error:
                print(f"error: {result.error}", file=sys.stderr)
            print(ATTRIBUTION)
            return 1 if result.status == "failed" else 0

        if args.command == "status":
            _print_status(update_status(_engine(settings)))
            return 0

        if args.command == "changes":
            engine = _engine(settings)
            try:
                if args.action == "list":
                    rows = list_changes(engine, include_decided=args.all)
                    if not rows:
                        print("No source changes" + ("" if args.all else " awaiting a decision"))
                    for row in rows:
                        kind = "material" if row["material"] else "metadata only"
                        print(
                            f"#{row['id']} match {row['source_match_id']} ({row['format']}) "
                            f"{row['status']}, {kind}, seen {_when(row['last_seen_at'])}"
                        )
                        for field_name, diff in list(row["differences"].items())[:12]:
                            print(f"    {field_name}: {diff}")
                    return 0
                if args.action == "apply":
                    done = apply_change(engine, settings, args.change_id, args.by, args.note)
                    print(
                        f"Applied change #{args.change_id} (import run #{done['import_run_id']});"
                        f" similarity: {done['similarity']}"
                    )
                    return 0
                dismiss_change(engine, args.change_id, args.by, args.note)
                print(f"Dismissed change #{args.change_id}; the imported version is kept")
                return 0
            except UpdateBusy as exc:
                print(f"error: {exc}; try again later", file=sys.stderr)
                return EXIT_BUSY
            except ChangeError as exc:
                raise CliError(str(exc)) from None

        if args.command == "report":
            engine = _engine(settings)
            run_id = args.run_id or latest_run_id(engine)
            if run_id is None:
                raise CliError("no import runs found")
            json_path, md_path = _report_for_run(engine, settings, run_id)
            print(f"Report for import run #{run_id}:\n  {md_path}\n  {json_path}")
            return 0
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 1  # pragma: no cover
