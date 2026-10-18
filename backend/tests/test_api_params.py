"""API behaviour that needs no database: validation, error envelopes, helpers."""

from datetime import date
from types import SimpleNamespace

import pytest

from app.api.v1.common import pagination
from app.api.v1.params import FormatName, StatsQuery
from app.core.errors import ApiError
from app.ingest.sources import MatchFormat
from app.services.catalog import _like_escape, result_text
from tests.conftest import ClientFactory, make_settings

SECRET = "pw-should-not-leak"


def test_unreachable_database_returns_503_without_details(client_factory: ClientFactory) -> None:
    client = client_factory(
        make_settings(
            database_url=f"postgresql://u:{SECRET}@127.0.0.1:1/x", db_connect_timeout_seconds=1
        ),
        raise_server_exceptions=False,
    )
    for url in ("/api/v1/players?q=kohli", "/api/v1/matches", "/api/v1/coverage"):
        response = client.get(url)
        assert response.status_code == 503, response.text
        error = response.json()["error"]
        assert error["code"] == "database_unavailable"
        assert error["request_id"] == response.headers["x-request-id"]
        assert SECRET not in response.text and "127.0.0.1" not in response.text


def test_database_not_configured(client) -> None:
    response = client.get("/api/v1/matches")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_not_configured"


def test_unknown_parameters_are_rejected_before_any_database_work(client) -> None:
    response = client.get("/api/v1/compare", params={"player_a": "ba607b88", "format_b": "odi"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unknown_parameter"


def test_format_names_and_filter_conversion() -> None:
    assert [f.engine for f in FormatName] == [
        MatchFormat.TEST,
        MatchFormat.ODI,
        MatchFormat.T20I,
        MatchFormat.IPL,
    ]
    query = StatsQuery(FormatName.odi, None, None, 3, None, 2)
    flt = query.to_filter()
    assert (flt.format, flt.opponent_id, flt.innings_number) == (MatchFormat.ODI, 3, 2)
    combined = StatsQuery(None, None, None, None, None, None).to_filter(combine_formats=True)
    assert combined.combine_formats and combined.format is None
    # "All formats" is international only: IPL is never part of a combined total.
    assert combined.formats == ["TEST", "ODI", "T20I"]
    season = StatsQuery(FormatName.ipl, None, None, None, None, None, 2020).to_filter()
    assert (season.format, season.date_from, season.date_to) == (
        MatchFormat.IPL,
        date(2020, 1, 1),
        date(2020, 12, 31),
    )
    team = StatsQuery(FormatName.ipl, None, None, None, None, None).to_filter(
        team_id=7, player_id="ba607b88"
    )
    assert (team.team_id, team.player_id) == (7, "ba607b88")
    with pytest.raises(ApiError) as excinfo:
        StatsQuery(None, None, None, None, None, None).to_filter()
    assert excinfo.value.code == "format_required"


@pytest.mark.parametrize(
    ("page", "size", "total", "pages", "has_next"),
    [(1, 20, 0, 0, False), (1, 20, 20, 1, False), (1, 20, 21, 2, True), (3, 10, 25, 3, False)],
)
def test_pagination(page, size, total, pages, has_next) -> None:
    meta = pagination(page, size, total)
    assert (meta.total_pages, meta.has_next) == (pages, has_next)


def _m(**kw):
    base = dict(
        outcome_winner_id=None,
        outcome_by_runs=None,
        outcome_by_wickets=None,
        outcome_by_innings=None,
        outcome_method=None,
        outcome_result=None,
        outcome_eliminator_id=None,
        outcome_bowl_out_id=None,
    )
    return SimpleNamespace(**{**base, **kw})


@pytest.mark.parametrize(
    ("match", "text"),
    [
        (_m(outcome_winner_id=1, outcome_by_runs=1), "India won by 1 run"),
        (_m(outcome_winner_id=1, outcome_by_wickets=7), "India won by 7 wickets"),
        (
            _m(outcome_winner_id=1, outcome_by_runs=12, outcome_by_innings=True),
            "India won by an innings and 12 runs",
        ),
        (
            _m(outcome_winner_id=2, outcome_by_runs=20, outcome_method="D/L"),
            "Kenya won by 20 runs (D/L)",
        ),
        (_m(outcome_winner_id=2, outcome_method="Awarded"), "Kenya won (Awarded)"),
        (
            _m(outcome_result="tie", outcome_eliminator_id=1),
            "Match tied (India won the super over)",
        ),
        (_m(outcome_result="tie", outcome_bowl_out_id=2), "Match tied (Kenya won the bowl-out)"),
        (_m(outcome_result="draw"), "Match drawn"),
        (_m(outcome_result="no result"), "No result"),
        (_m(), "Result not recorded"),
    ],
)
def test_result_text(match, text: str) -> None:
    assert result_text(match, {1: "India", 2: "Kenya"}) == text


def test_like_escape() -> None:
    assert _like_escape(r"50%_a\b") == r"50\%\_a\\b"
