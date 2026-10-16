"""Data-quality validation rules on real fixtures and deliberately broken variants."""

import pytest

from app.ingest.parse import parse_match
from app.ingest.validate import validate_match
from tests.ingest_support import FIXTURE_IDS, derived, fixture_bytes


def validate(match_id: str, data: bytes | None = None):
    match = parse_match(data or fixture_bytes(match_id), f"{match_id}.json", "fixture.zip")
    return validate_match(match)


def codes(result, severity: str | None = None) -> set[str]:
    return {i.code for i in result.issues if severity is None or i.severity == severity}


@pytest.mark.parametrize("match_id", [m for ids in FIXTURE_IDS.values() for m in ids])
def test_real_fixtures_have_no_errors(match_id: str) -> None:
    assert not validate(match_id).has_errors


def test_suspicious_but_genuine_records_are_flagged_not_rejected() -> None:
    assert "undocumented_wicket_kind" in codes(validate("1283034"), "warning")  # retired not out
    assert "multiple_wickets_one_ball" in codes(validate("1535418"), "warning")


def test_missing_optional_metadata_is_reported() -> None:
    assert "umpires" in validate("1511998").missing_optional


def _first_delivery(data):
    return data["innings"][0]["overs"][0]["deliveries"][0]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda d: _first_delivery(d).update(batter="Unknown Person"), "unmapped_player"),
        (lambda d: d["info"]["toss"].update(winner="Atlantis"), "unknown_team"),
        (lambda d: d["innings"][0].update(team="Atlantis"), "unknown_team"),
        (
            lambda d: d["info"]["registry"]["people"].update({"X Y": "NOTHEX!!"}),
            "invalid_registry_identifier",
        ),
        (lambda d: d["innings"][0]["overs"][1].update(over=0), "duplicate_over"),
    ],
)
def test_structural_problems_are_errors(change, code: str) -> None:
    result = validate("1424761", derived("1424761", change))
    assert result.has_errors
    assert code in codes(result, "error")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda d: _first_delivery(d)["runs"].update(total=99), "runs_total_mismatch"),
        (lambda d: _first_delivery(d).update(extras={"byes": 3}), "extras_sum_mismatch"),
        (lambda d: _first_delivery(d)["runs"].update(batter=8, total=8), "batter_runs_above_six"),
        (lambda d: d["info"].update(dates=["2024-03-21", "2024-03-20"]), "dates_not_ordered"),
        (lambda d: d["info"].update(overs=50), "overs_limit_above_format_standard"),
    ],
)
def test_suspicious_values_are_warnings(change, code: str) -> None:
    result = validate("1424761", derived("1424761", change))
    assert code in codes(result, "warning")


def test_seven_legal_balls_flagged_unless_source_marks_over_miscounted() -> None:
    def add_legal_ball(d):
        over = d["innings"][0]["overs"][0]["deliveries"]
        over.append(dict(over[-1], extras={}, runs={"batter": 0, "extras": 0, "total": 0}))
        over[-1].pop("wickets", None)

    flagged = validate("1424761", derived("1424761", add_legal_ball))
    assert "over_too_many_legal_balls" in codes(flagged, "warning")

    def add_and_mark(d):
        add_legal_ball(d)
        d["innings"][0]["miscounted_overs"] = {"0": {"balls": 7}}  # keys are 0-based overs

    assert "over_too_many_legal_balls" not in codes(
        validate("1424761", derived("1424761", add_and_mark))
    )


def test_unmapped_name_issue_carries_context() -> None:
    result = validate(
        "1424761", derived("1424761", lambda d: _first_delivery(d).update(bowler="Q Z"))
    )
    issue = next(i for i in result.issues if i.code == "unmapped_player")
    assert issue.context["name"] == "Q Z" and issue.context["role"] == "bowler"
    assert issue.source_match_id == "1424761"
