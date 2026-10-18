"""Selection, filtering and reporting through the pipeline, without a database."""

import json
from datetime import date

import pytest

from app.ingest.cli import main
from app.ingest.pipeline import Selection, parse_readme, run_validate
from app.ingest.report import build_report, write_report
from app.ingest.sources import MatchFormat
from tests.ingest_support import (
    FIXTURE_IDS,
    FIXTURE_PEOPLE,
    FIXTURES,
    build_raw_dir,
    derived,
    fixture_bytes,
)

ALL = list(MatchFormat)
T20_ARCHIVE = "t20s_male_json"


def selection(formats=ALL, date_from=None, date_to=None) -> Selection:
    return Selection(formats=list(formats), date_from=date_from, date_to=date_to)


def test_all_fixtures_are_selected_without_date_bounds(tmp_path) -> None:
    stats = run_validate(build_raw_dir(tmp_path), selection())
    assert dict(stats.selected) == {"TEST": 2, "ODI": 2, "T20I": 11, "IPL": 3}
    assert sum(stats.rejected.values()) == 0
    assert stats.withheld_by_archive == {
        "tests_male_json.zip": 14,
        "odis_male_json.zip": 159,
        "t20s_male_json.zip": 163,
    }
    assert stats.register["people_csv_rows"] == FIXTURE_PEOPLE


def test_default_style_date_range_selects_2023_onwards(tmp_path) -> None:
    stats = run_validate(build_raw_dir(tmp_path), selection(date_from=date(2023, 1, 1)))
    assert dict(stats.selected) == {"TEST": 1, "ODI": 1, "T20I": 6, "IPL": 1}
    assert dict(stats.skipped_out_of_range) == {"TEST": 1, "ODI": 1, "T20I": 5, "IPL": 2}
    assert all(year >= "2023" for v in stats.by_format_year.values() for year in v)
    assert stats.coverage["T20I"] == ["2023-10-14", "2026-05-24"]


def test_upper_date_bound_and_format_filter(tmp_path) -> None:
    stats = run_validate(
        build_raw_dir(tmp_path), selection([MatchFormat.T20I], date(2022, 1, 1), date(2023, 12, 31))
    )
    assert dict(stats.selected) == {"T20I": 4}
    assert set(stats.discovered) == {"T20I"}  # other archives were not even opened


def test_dates_are_rechecked_when_readme_index_is_absent(tmp_path) -> None:
    raw = build_raw_dir(tmp_path, include_readme=False)
    stats = run_validate(raw, selection(date_from=date(2023, 1, 1)))
    assert dict(stats.selected) == {"TEST": 1, "ODI": 1, "T20I": 6, "IPL": 1}


def test_only_men_international_t20_is_imported_from_t20_archive(tmp_path) -> None:
    members = {f"{m}.json": fixture_bytes(m) for m in FIXTURE_IDS[T20_ARCHIVE]}
    members["9000001.json"] = derived("1424761", lambda d: d["info"].update(team_type="club"))
    members["9000002.json"] = derived("1424761", lambda d: d["info"].update(match_type="IT20"))
    members["9000003.json"] = derived("1424761", lambda d: d["info"].update(gender="female"))
    stats = run_validate(
        build_raw_dir(tmp_path, members={T20_ARCHIVE: members}), selection([MatchFormat.T20I])
    )
    assert stats.selected["T20I"] == 11
    assert dict(stats.excluded) == {"team_type_club": 1, "match_type_IT20": 1, "gender_female": 1}


def test_invalid_json_and_invalid_records_are_rejected_not_fatal(tmp_path) -> None:
    members = {f"{m}.json": fixture_bytes(m) for m in FIXTURE_IDS[T20_ARCHIVE]}
    members["9000010.json"] = b"{ this is not json"
    members["9000011.json"] = derived(
        "1424761",
        lambda d: d["innings"][0]["overs"][0]["deliveries"][0].update(batter="Not Registered"),
    )
    stats = run_validate(
        build_raw_dir(tmp_path, members={T20_ARCHIVE: members}), selection([MatchFormat.T20I])
    )
    assert stats.selected["T20I"] == 11 and stats.rejected["T20I"] == 2
    codes = {code for (severity, code) in stats.issue_counts if severity == "error"}
    assert {"invalid_json", "unmapped_player"} <= codes
    unmapped = next(i for i in stats.issues if i.code == "unmapped_player")
    assert unmapped.context["register_candidates"] == []  # suggestions only, never applied


def test_duplicate_source_ids_across_archives_are_reported(tmp_path) -> None:
    odis = {f"{m}.json": fixture_bytes(m) for m in FIXTURE_IDS["odis_male_json"]}
    odis["1424761.json"] = fixture_bytes("1424761")  # same ID as a T20I fixture
    stats = run_validate(build_raw_dir(tmp_path, members={"odis_male_json": odis}), selection())
    assert stats.duplicates == ["1424761"]


def test_malformed_and_missing_archives_are_reported(tmp_path) -> None:
    raw = build_raw_dir(tmp_path)
    (raw / "cricsheet" / "odis_male_json.zip").write_bytes(b"not a zip")
    (raw / "cricsheet" / "tests_male_json.zip").unlink()
    stats = run_validate(raw, selection())
    assert stats.files["odis_male_json.zip"]["status"] == "rejected"
    assert stats.files["tests_male_json.zip"]["status"] == "missing"
    assert {("error", "archive_invalid"), ("error", "archive_missing")} <= set(stats.issue_counts)
    assert stats.selected["T20I"] == 11


def test_parse_readme() -> None:
    text = (FIXTURES / "readme" / "tests_male_json.txt").read_text(encoding="utf-8")
    index, withheld = parse_readme(text)
    assert index == {"1387604": date(2024, 1, 3), "352662": date(2009, 2, 13)}
    assert withheld == 14


def test_report_is_written_as_json_and_markdown(tmp_path) -> None:
    stats = run_validate(build_raw_dir(tmp_path / "raw"), selection(date_from=date(2023, 1, 1)))
    report = build_report(stats.as_dict(), issues_sample=[vars(i) for i in stats.issues])
    json_path, md_path = write_report(report, tmp_path / "processed", "validate_test")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["run"]["matches"]["selected"] == {"TEST": 1, "ODI": 1, "T20I": 6, "IPL": 1}
    assert data["run"]["selection"]["date_from"] == "2023-01-01"
    assert "Afghanistan" in " ".join(data["coverage_notes"])
    assert "ODC" in data["attribution"] or "Open Data Commons" in data["attribution"]
    markdown = md_path.read_text(encoding="utf-8")
    for heading in ("## Coverage and limitations", "## Matches", "## Validation findings"):
        assert heading in markdown
    assert (tmp_path / "processed" / "quality_reports" / "latest.md").exists()


def test_cli_validate_writes_report(tmp_path, monkeypatch, capsys) -> None:
    from app.core import config

    raw = build_raw_dir(tmp_path / "raw")
    monkeypatch.setenv("DATA_RAW_DIR", str(raw))
    monkeypatch.setenv("DATA_PROCESSED_DIR", str(tmp_path / "processed"))
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings(_env_file=None))
    monkeypatch.setattr("app.ingest.cli.get_settings", lambda: config.Settings(_env_file=None))
    assert main(["validate", "--formats", "test", "--from", "2023-01-01"]) == 0
    out = capsys.readouterr().out
    assert "TEST from 2023-01-01" in out and "Report:" in out
    assert main(["validate", "--from", "2024-01-01", "--to", "2023-01-01"]) == 2


@pytest.mark.parametrize("argv", [["validate", "--formats", "t20"], ["import", "--formats", "x"]])
def test_cli_rejects_unknown_formats(argv, monkeypatch, capsys) -> None:
    from app.core import config

    monkeypatch.setattr("app.ingest.cli.get_settings", lambda: config.Settings(_env_file=None))
    assert main(argv) == 2
    assert "Unknown format" in capsys.readouterr().err
