"""Data-quality report (machine-readable JSON + human-readable Markdown) in DATA_PROCESSED_DIR.

The report combines the run's counters (files, selection, rejections, issues) with checks run
directly against the database (totals, coverage, duplicate keys, suspicious values), so it
describes what is actually stored rather than what the importer believed it stored.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text

from app.ingest.sources import ATTRIBUTION, LICENCE_URL

REPORT_SUBDIR = "quality_reports"

COVERAGE_NOTES = [
    "Source: Cricsheet ball-by-ball data for men's international Test, ODI and T20I matches "
    "(match_type T20 + team_type international; non-official IT20 matches excluded) and the "
    "men's Indian Premier League (IPL; the only club competition imported, kept as a separate "
    "format and never added to international totals).",
    "Cricsheet does not cover all historical international cricket: men's ball-by-ball data "
    "starts around 2001 and earlier careers are only partly covered.",
    "Cricsheet currently withholds matches involving Afghanistan's men's team or played in the "
    "Afghanistan Premier League (since 14 November 2024; "
    "https://cricsheet.org/article/explanation-for-withholding-of-afghanistani-matches). "
    "Records of Afghanistan players, and opponents' records against Afghanistan, are incomplete.",
    "Only the selected date range is imported; matches outside it are not in the database.",
    "Missing source values are stored as NULL and must be shown as 'not available', never 0.",
]

# Each query returns rows of (format, value...). Run only against an imported database.
_DB_QUERIES: dict[str, str] = {
    "matches_by_format": """
        SELECT format, count(*) AS matches, min(start_date)::text AS first_start,
               max(start_date)::text AS last_start
        FROM matches GROUP BY format ORDER BY format""",
    "matches_by_format_year": """
        SELECT format, extract(year FROM start_date)::int AS year, count(*) AS matches
        FROM matches GROUP BY 1, 2 ORDER BY 1, 2""",
    "deliveries_by_format": """
        SELECT m.format, count(d.id) AS deliveries, count(DISTINCT d.batter_id) AS batters,
               count(DISTINCT d.bowler_id) AS bowlers
        FROM deliveries d JOIN innings i ON i.id = d.innings_id JOIN matches m ON m.id = i.match_id
        GROUP BY m.format ORDER BY m.format""",
    "players_by_format": """
        SELECT m.format, count(DISTINCT mp.person_id) AS players
        FROM match_players mp JOIN matches m ON m.id = mp.match_id
        GROUP BY m.format ORDER BY m.format""",
    "wickets_by_kind": """
        SELECT kind, count(*) AS wickets FROM wickets GROUP BY kind ORDER BY count(*) DESC""",
    "missing_optional_by_format": """
        SELECT format,
               count(*) FILTER (WHERE venue_name IS NULL) AS venue,
               count(*) FILTER (WHERE city IS NULL) AS city,
               count(*) FILTER (WHERE event_name IS NULL) AS event_name,
               count(*) FILTER (WHERE match_type_number IS NULL) AS match_type_number,
               count(*) FILTER (WHERE toss_winner_id IS NULL) AS toss_winner,
               count(*) FILTER (WHERE outcome_winner_id IS NULL AND outcome_result IS NULL)
                   AS outcome,
               count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM match_awards a
                                                  WHERE a.match_id = matches.id))
                   AS player_of_match,
               count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM match_officials o
                                                  WHERE o.match_id = matches.id
                                                    AND o.role = 'umpire')) AS umpires,
               count(*) FILTER (WHERE venue_id IS NOT NULL
                                  AND NOT EXISTS (SELECT 1 FROM venues v WHERE v.id = venue_id
                                                  AND v.cricsheet_id IS NOT NULL))
                   AS venue_registry_id,
               count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM innings i
                                                  WHERE i.match_id = matches.id)) AS innings
        FROM matches GROUP BY format ORDER BY format""",
}

_SCALAR_CHECKS: dict[str, str] = {
    "duplicate_source_match_ids": """
        SELECT count(*) FROM (SELECT source_match_id FROM matches
                              GROUP BY 1 HAVING count(*) > 1) x""",
    "duplicate_delivery_sequence_keys": """
        SELECT count(*) FROM (SELECT innings_id, sequence FROM deliveries
                              GROUP BY 1, 2 HAVING count(*) > 1) x""",
    "duplicate_delivery_over_ball_keys": """
        SELECT count(*) FROM (SELECT innings_id, over_number, ball_in_over FROM deliveries
                              GROUP BY 1, 2, 3 HAVING count(*) > 1) x""",
    "duplicate_legal_ball_labels": """
        SELECT count(*) FROM (SELECT innings_id, ball_label FROM deliveries
                              WHERE wides = 0 AND noballs = 0 AND ball_label IS NOT NULL
                              GROUP BY 1, 2 HAVING count(*) > 1) x""",
    "innings_sequence_gaps": """
        SELECT count(*) FROM (SELECT innings_id FROM deliveries GROUP BY 1
                              HAVING max(sequence) <> count(*)) x""",
    "innings_number_gaps": """
        SELECT count(*) FROM (SELECT match_id FROM innings GROUP BY 1
                              HAVING max(innings_number) <> count(*)) x""",
    "runs_total_mismatch": """
        SELECT count(*) FROM deliveries WHERE runs_batter + runs_extras <> runs_total""",
    "extras_breakdown_mismatch": """
        SELECT count(*) FROM deliveries
        WHERE wides + noballs + byes + legbyes + penalty <> runs_extras""",
    "batter_runs_above_six": "SELECT count(*) FROM deliveries WHERE runs_batter > 6",
    "people_not_in_register": "SELECT count(*) FROM people WHERE NOT in_register",
    "people_total": "SELECT count(*) FROM people",
    "unique_players_in_matches": "SELECT count(DISTINCT person_id) FROM match_players",
    "deliveries_total": "SELECT count(*) FROM deliveries",
    "matches_total": "SELECT count(*) FROM matches",
    "super_over_innings": "SELECT count(*) FROM innings WHERE is_super_over",
    "unnamed_substitute_fielders": """
        SELECT count(*) FROM wicket_fielders WHERE person_id IS NULL AND is_substitute""",
}


def database_checks(engine: Engine) -> dict[str, Any]:
    result: dict[str, Any] = {}
    with engine.connect() as conn:
        for key, sql in _SCALAR_CHECKS.items():
            result[key] = conn.execute(text(sql)).scalar_one()
        for key, sql in _DB_QUERIES.items():
            res = conn.execute(text(sql))
            columns = list(res.keys())
            if len(set(columns)) != len(columns):
                raise ValueError(f"report query {key!r} has duplicate column names")
            result[key] = [dict(zip(columns, row, strict=True)) for row in res]
    return result


def build_report(
    summary: dict[str, Any],
    *,
    run: dict[str, Any] | None = None,
    database: dict[str, Any] | None = None,
    manifest: dict[str, Any] | None = None,
    issues_sample: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "report_version": 1,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "attribution": ATTRIBUTION,
        "licence": LICENCE_URL,
        "coverage_notes": COVERAGE_NOTES,
        "import_run": run,
        "downloads": manifest or {},
        "run": summary,
        "database": database,
        "issues_sample": issues_sample or [],
    }


def write_report(report: dict[str, Any], processed_dir: Path, stem: str) -> tuple[Path, Path]:
    directory = processed_dir / REPORT_SUBDIR
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"{stem}.json"
    md_path = directory / f"{stem}.md"
    payload = json.dumps(report, indent=2, default=str)
    markdown = render_markdown(report)
    json_path.write_text(payload, encoding="utf-8")
    md_path.write_text(markdown, encoding="utf-8")
    (directory / "latest.json").write_text(payload, encoding="utf-8")
    (directory / "latest.md").write_text(markdown, encoding="utf-8")
    return json_path, md_path


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return "_none_\n"
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join("—" if v is None else str(v) for v in row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    run = report["run"]
    matches = run["matches"]
    sel = run["selection"]
    db = report.get("database")
    out: list[str] = ["# Cricsheet data-quality report", ""]
    out += [f"Generated: {report['generated_at']}  ", f"Command: `{run['command']}`  "]
    if report.get("import_run"):
        r = report["import_run"]
        out += [
            f"Import run: #{r['id']} — status **{r['status']}** "
            f"(started {r['started_at']}, finished {r['finished_at']})  "
        ]
    out += [f"Selection: {sel['description']} ({sel['date_rule']})", ""]
    out += ["## Coverage and limitations", ""] + [f"- {n}" for n in report["coverage_notes"]]
    out += ["", f"_{report['attribution']}_", ""]

    out += ["## Files", ""]
    downloads = report.get("downloads") or {}
    out.append(
        _table(
            ["File", "Status", "Match files", "Bytes", "SHA-256", "Downloaded"],
            [
                [
                    name,
                    info.get("status"),
                    info.get("match_files"),
                    downloads.get(_key_for(name, downloads), {}).get("bytes"),
                    (downloads.get(_key_for(name, downloads), {}).get("sha256") or "")[:12] or None,
                    downloads.get(_key_for(name, downloads), {}).get("downloaded_at"),
                ]
                for name, info in run["files"].items()
            ],
        )
    )
    if run.get("withheld_by_archive_readme"):
        out.append("Withheld matches stated in each archive's README.txt (Afghanistan policy):\n")
        out.append(
            _table(
                ["Archive", "Withheld"],
                [[k, v] for k, v in run["withheld_by_archive_readme"].items()],
            )
        )
    if run.get("register"):
        out += ["Register: " + ", ".join(f"{k} = {v}" for k, v in run["register"].items()), ""]

    out += ["## Matches", ""]
    formats = sorted(set(matches["discovered"]) | set(matches["selected"]))
    loaded = matches.get("loaded", {})
    out.append(
        _table(
            ["Format", "Discovered", "Out of date range", "Selected", "Rejected"],
            [
                [
                    f,
                    matches["discovered"].get(f, 0),
                    matches["skipped_out_of_date_range"].get(f, 0),
                    matches["selected"].get(f, 0),
                    matches["rejected"].get(f, 0),
                ]
                for f in formats
            ],
        )
    )
    if loaded:
        out.append("Loaded: " + ", ".join(f"{k} = {v}" for k, v in sorted(loaded.items())) + "\n")
    if matches["excluded"]:
        out.append(
            "Excluded by classification: "
            + ", ".join(f"{k} = {v}" for k, v in matches["excluded"].items())
            + "\n"
        )
    out.append(f"Duplicate source IDs across archives: {len(matches['duplicate_source_ids'])}\n")
    out += ["Selected matches by format and year (match start date):", ""]
    years = sorted({y for v in matches["selected_by_format_and_year"].values() for y in v})
    out.append(
        _table(
            ["Format", *years],
            [
                [f, *[v.get(y, 0) for y in years]]
                for f, v in sorted(matches["selected_by_format_and_year"].items())
            ],
        )
    )
    out.append(
        f"Deliveries: selected {run['deliveries']['selected']}, "
        f"loaded (new or changed) {run['deliveries']['loaded']}\n"
    )

    if db:
        out += ["## Database contents (all imported data)", ""]
        out.append(
            _table(
                ["Format", "Matches", "First start date", "Last start date"],
                [
                    [r["format"], r["matches"], r["first_start"], r["last_start"]]
                    for r in db["matches_by_format"]
                ],
            )
        )
        out.append(
            _table(
                ["Format", "Deliveries", "Distinct batters", "Distinct bowlers"],
                [
                    [r["format"], r["deliveries"], r["batters"], r["bowlers"]]
                    for r in db["deliveries_by_format"]
                ],
            )
        )
        out.append(
            _table(
                ["Format", "Distinct players (in XIs)"],
                [[r["format"], r["players"]] for r in db["players_by_format"]],
            )
        )
        out += ["### Integrity and suspicious-value checks", ""]
        out.append(_table(["Check", "Count"], [[k, db[k]] for k in _SCALAR_CHECKS]))
        out += ["### Missing optional metadata (matches with no value; stored as NULL)", ""]
        rows = db["missing_optional_by_format"]
        if rows:
            cols = [c for c in rows[0] if c != "format"]
            out.append(
                _table(["Format", *cols], [[r["format"], *[r[c] for c in cols]] for r in rows])
            )
        out += ["### Dismissal kinds", ""]
        out.append(
            _table(["Kind", "Count"], [[r["kind"], r["wickets"]] for r in db["wickets_by_kind"]])
        )
    else:
        out += ["## Missing optional metadata (selected matches)", ""]
        mo = run["missing_optional_metadata"]
        fields = sorted({k for v in mo.values() for k in v})
        out.append(
            _table(
                ["Format", *fields],
                [[f, *[v.get(k, 0) for k in fields]] for f, v in sorted(mo.items())],
            )
        )

    out += [
        "## Validation findings",
        "",
        "Errors reject a match (nothing is guessed). Warnings are stored unchanged but flagged.",
        "",
    ]
    out.append(
        _table(
            ["Severity", "Code", "Count"],
            [[i["severity"], i["code"], i["count"]] for i in run["issue_counts"]],
        )
    )
    sample = report.get("issues_sample") or []
    if sample:
        out += [f"Examples (first {len(sample)}):", ""]
        out.append(
            _table(
                ["Severity", "Code", "Match", "Message"],
                [
                    [i["severity"], i["code"], i.get("source_match_id"), i["message"]]
                    for i in sample
                ],
            )
        )
    out += [
        "## How to read this report",
        "",
        "- **Rejected** matches failed an error-level check and were not imported.",
        "- **Unchanged** matches were already imported with identical file content.",
        "- Integrity checks marked `duplicate_*` or `*_gaps` must be 0; non-zero means a bug.",
        "- Suspicious-value counts (e.g. `batter_runs_above_six`) are genuine source records "
        "that were kept as supplied; review them before relying on affected statistics.",
        "- Missing metadata is not zero: e.g. a missing city is unknown, not 'no city'.",
        "",
    ]
    return "\n".join(out)


def _key_for(filename: str, downloads: dict[str, Any]) -> str:
    for key, info in downloads.items():
        if info.get("filename") == filename:
            return key
    return filename
