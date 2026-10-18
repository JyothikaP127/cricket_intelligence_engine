"""The deployment checker's coverage rules (fake site responses; no network)."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_deployment.py"
_spec = importlib.util.spec_from_file_location("check_deployment", SCRIPT)
check_deployment = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_deployment)

INTERNATIONAL = [
    {"format": "test", "matches": 896, "first_match_date": "2001-12-19"},
    {"format": "odi", "matches": 2596, "first_match_date": "2002-06-27"},
    {"format": "t20i", "matches": 3626, "first_match_date": "2005-02-17"},
]
IPL = {"format": "ipl", "matches": 1243, "first_match_date": "2008-04-18"}


def stats(*formats: str) -> dict:
    return {"results": [{"format": f, "sample": {"matches": 5}} for f in formats]}


class FakeSite:
    def __init__(self, dataset: list[dict], unfiltered: tuple[str, ...]) -> None:
        self.dataset = dataset
        self.unfiltered = unfiltered

    def request(self, method: str, path: str, body=None):
        headers = {"cache-control": "no-store"}
        if path == "/api/v1/coverage":
            cov = {"dataset": self.dataset, "requested_from": "2000-01-01"}
            return 200, {"coverage": cov}, headers, 0.0
        if path.endswith("/stats?format=ipl"):
            return 200, stats("ipl"), headers, 0.0
        if path.endswith("/stats"):
            return 200, stats(*self.unfiltered), headers, 0.0
        if path.startswith("/api/v1/players?q="):
            return 200, {"items": [{"id": check_deployment.KOHLI}]}, headers, 0.0
        if "/stats?" in path:
            return 200, {"results": [{"sample": {"matches": 15}}]}, headers, 0.0
        if path.startswith("/api/v1/players/") and path.endswith("/similar?format=test"):
            body = {
                "eligible": True,
                "results": [{}],
                "features_stale": False,
                "features_built_at": "",
            }
            return 200, body, headers, 0.0
        if path.startswith("/api/v1/matches/"):
            return 200, {"innings": [{}]}, headers, 0.0
        if path == "/api/v1/players/ffffffff":
            return 404, {"error": {"code": "player_not_found"}}, headers, 0.0
        return 200, {}, headers, 0.0


def results(site: FakeSite, total: int, ipl: int | None) -> dict[str, bool]:
    report = check_deployment.Report()
    check_deployment.check_api(site, report, total, ipl)
    return {c["check"]: c["ok"] for c in report.checks}


def test_international_only_coverage_still_passes() -> None:
    checks = results(FakeSite(INTERNATIONAL, ("test", "odi", "t20i")), 7118, None)
    assert checks["coverage lists Test, ODI and T20I"] and checks["no unexpected formats"]
    assert checks["imported match count"]
    assert "IPL match count" not in checks  # IPL is optional coverage


def test_ipl_coverage_is_accepted_counted_and_kept_separate() -> None:
    checks = results(FakeSite([*INTERNATIONAL, IPL], ("test", "odi", "t20i")), 8361, 1243)
    for name in (
        "coverage lists Test, ODI and T20I",
        "no unexpected formats",
        "imported match count",
        "IPL match count",
        "IPL coverage starts with the 2008 season",
        "historical coverage (pre-2005 matches)",
        "unfiltered statistics are international only",
        "IPL statistics are served separately",
    ):
        assert checks[name], name


@pytest.mark.parametrize(
    ("dataset", "unfiltered", "total", "ipl", "failing"),
    [
        ([*INTERNATIONAL, IPL], ("test", "odi", "t20i"), 8361, 1200, "IPL match count"),
        (INTERNATIONAL, ("test", "odi", "t20i"), 7118, 1243, "IPL match count"),
        ([*INTERNATIONAL, IPL], ("test", "odi", "t20i"), 7118, None, "imported match count"),
        (
            [*INTERNATIONAL, IPL],
            ("test", "odi", "t20i", "ipl"),
            8361,
            1243,
            "unfiltered statistics are international only",
        ),
        (INTERNATIONAL[:2], ("test", "odi"), 3492, None, "coverage lists Test, ODI and T20I"),
        (
            [*INTERNATIONAL, {"format": "bbl", "matches": 1, "first_match_date": "2012-01-01"}],
            ("test", "odi", "t20i"),
            7119,
            None,
            "no unexpected formats",
        ),
    ],
)
def test_problems_are_reported(dataset, unfiltered, total, ipl, failing) -> None:
    assert results(FakeSite(dataset, unfiltered), total, ipl)[failing] is False
