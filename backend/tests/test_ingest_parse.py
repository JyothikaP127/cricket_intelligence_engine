"""Parsing real Cricsheet fixtures, format classification and identity mapping."""

from datetime import date
from decimal import Decimal

import pytest

from app.ingest.formats import classify, parse_formats
from app.ingest.identity import MatchIdentities, UnmappedName, load_register
from app.ingest.parse import MatchParseError, parse_match
from app.ingest.sources import MatchFormat
from tests.ingest_support import FIXTURE_IDS, FIXTURE_PEOPLE, FIXTURES, derived, fixture_bytes


def parse(match_id: str, data: bytes | None = None):
    return parse_match(data or fixture_bytes(match_id), f"{match_id}.json", "fixture.zip")


@pytest.mark.parametrize("match_id", [m for ids in FIXTURE_IDS.values() for m in ids])
def test_every_fixture_parses(match_id: str) -> None:
    match = parse(match_id)
    assert match.source_match_id == match_id
    assert match.format is not None
    for innings in match.innings:
        assert [d.sequence for d in innings.deliveries] == list(
            range(1, len(innings.deliveries) + 1)
        )


@pytest.mark.parametrize(
    ("match_id", "expected"),
    [
        ("1387604", MatchFormat.TEST),
        ("1554409", MatchFormat.ODI),
        ("1424761", MatchFormat.T20I),
        ("1359475", MatchFormat.IPL),
    ],
)
def test_all_four_formats(match_id: str, expected: MatchFormat) -> None:
    assert parse(match_id).format == expected


@pytest.mark.parametrize(
    ("event", "expected", "reason"),
    [
        ("Indian Premier League", MatchFormat.IPL, ""),
        ("Big Bash League", None, "team_type_club"),
        ("indian premier league", None, "team_type_club"),  # exact name only
        (None, None, "team_type_club"),
    ],
)
def test_only_the_ipl_is_accepted_among_club_competitions(event, expected, reason) -> None:
    assert classify("T20", "club", "male", event) == (expected, reason)
    # An IPL-named event that is not a men's club T20 is never IPL.
    assert classify("T20", "club", "female", event)[0] is None
    assert classify("ODM", "club", "male", event)[0] is None
    assert classify("T20", "international", "male", event)[0] is MatchFormat.T20I


def test_ipl_fixture_keeps_raw_season_and_impact_player_replacements() -> None:
    match = parse("1216547")
    assert (match.format, match.season, match.team_type) == (MatchFormat.IPL, "2020/21", "club")
    impact = parse("1359475")
    replacements = [r for i in impact.innings for d in i.deliveries for r in d.replacements]
    assert {r.reason for r in replacements} == {"impact_player"}
    assert {r.in_name for r in replacements} == {"TU Deshpande", "B Sai Sudharsan"}
    for r in replacements:  # both the incoming and replaced players are in the squad
        assert r.team is not None
        assert {r.in_name, r.out_name} <= set(impact.players[r.team])


@pytest.mark.parametrize(
    ("match_type", "team_type", "gender", "expected", "reason"),
    [
        ("T20", "international", "male", MatchFormat.T20I, ""),
        ("IT20", "international", "male", None, "match_type_IT20"),
        ("T20", "club", "male", None, "team_type_club"),
        ("T20", "international", "female", None, "gender_female"),
        ("Test", "international", "male", MatchFormat.TEST, ""),
        ("ODI", "international", "male", MatchFormat.ODI, ""),
        ("ODM", "club", "male", None, "team_type_club"),
        ("MDM", "international", "male", None, "match_type_MDM"),
    ],
)
def test_classification(match_type, team_type, gender, expected, reason) -> None:
    assert classify(match_type, team_type, gender) == (expected, reason)


def test_domestic_and_unofficial_t20_variants_are_excluded() -> None:
    club = parse("1424761", derived("1424761", lambda d: d["info"].update(team_type="club")))
    it20 = parse("1424761", derived("1424761", lambda d: d["info"].update(match_type="IT20")))
    assert (club.format, club.excluded_reason) == (None, "team_type_club")
    assert (it20.format, it20.excluded_reason) == (None, "match_type_IT20")


def test_parse_formats() -> None:
    assert parse_formats(None) == list(MatchFormat)
    assert parse_formats(["t20i,TEST", "test"]) == [MatchFormat.T20I, MatchFormat.TEST]
    with pytest.raises(ValueError, match="Unknown format"):
        parse_formats(["t20"])


def test_test_match_metadata_and_ordering() -> None:
    m = parse("1387604")
    assert m.teams == ("South Africa", "India")
    assert m.dates == [date(2024, 1, 3), date(2024, 1, 4)]
    assert (m.start_date, m.end_date) == (date(2024, 1, 3), date(2024, 1, 4))
    assert m.overs_limit is None  # Tests have no overs limit; not defaulted
    assert (m.outcome_winner, m.outcome_by_wickets, m.outcome_by_runs) == ("India", 7, None)
    assert [i.number for i in m.innings] == [1, 2, 3, 4]
    first = m.innings[0].deliveries[0]
    assert (first.over_number, first.ball_in_over, first.ball_label) == (0, 1, "0.1")
    assert m.registry[first.batter] and len(m.registry[first.batter]) == 8


def test_super_over_innings_are_flagged() -> None:
    m = parse("1187669")
    assert [i.is_super_over for i in m.innings] == [False, False, True, True]
    assert (m.outcome_result, m.outcome_eliminator, m.outcome_winner) == ("tie", "England", None)


def test_extras_and_penalty_runs() -> None:
    deliveries = [d for i in parse("1298152").innings for d in i.deliveries]
    penalty = [d for d in deliveries if "penalty" in d.extras]
    assert penalty and all(d.runs_extras == sum(d.extras.values()) for d in deliveries)
    wides = next(d for d in deliveries if "wides" in d.extras)
    assert not wides.is_legal and wides.runs_batter == 0


def test_wickets_unusual_dismissals_and_unnamed_substitutes() -> None:
    kinds = {w.kind for i in parse("1283034").innings for d in i.deliveries for w in d.wickets}
    assert "retired not out" in kinds

    fielders = [
        f
        for i in parse("1424761").innings
        for d in i.deliveries
        for w in d.wickets
        for f in w.fielders
    ]
    assert any(f.name is None and f.substitute for f in fielders)

    multi = [d for i in parse("1535418").innings for d in i.deliveries if len(d.wickets) > 1]
    assert multi and [w.kind for w in multi[0].wickets] == ["bowled", "run out"]


def test_replacements_reviews_absent_hurt_and_non_boundary() -> None:
    reps = [r for i in parse("1400988").innings for d in i.deliveries for r in d.replacements]
    assert reps and all(r.kind in ("match", "role") and r.reason for r in reps)
    reviews = [d.review for i in parse("1415706").innings for d in i.deliveries if d.review]
    assert reviews and {r.decision for r in reviews} <= {"struck down", "upheld"}
    assert any(i.absent_hurt for i in parse("1349128").innings)
    nb = [d for i in parse("1141835").innings for d in i.deliveries if d.non_boundary]
    assert nb and all(d.non_boundary is True for d in nb)


def test_missing_optional_fields_become_none_not_zero() -> None:
    m = parse("1511998")  # no officials in the source
    assert m.officials == {}
    awarded = parse("1407719")
    assert awarded.outcome_method == "Awarded"
    assert (awarded.outcome_by_runs, awarded.outcome_by_wickets) == (None, None)
    no_result = parse("932861")
    assert (no_result.outcome_winner, no_result.outcome_result) == (None, "no result")


def test_venue_registry_ids_from_data_version_1_3() -> None:
    m = parse("1554409")
    assert m.data_version == "1.3.0"
    assert m.venue_registry_id is not None and len(m.venue_registry_id) == 8
    assert parse("1387604").venue_registry_id is None


def test_target_and_powerplays_keep_source_values() -> None:
    innings = parse("1424761").innings[1]
    assert innings.target_runs is not None
    assert isinstance(innings.target_overs, Decimal)
    assert innings.powerplays[0].from_ball == Decimal("0.1")


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        (b"{not json", "invalid_json"),
        (b"[]", "invalid_structure"),
        (b'{"meta": {}, "info": {}, "innings": []}', "missing_required_field"),
    ],
)
def test_invalid_json_and_structure(payload: bytes, code: str) -> None:
    with pytest.raises(MatchParseError) as excinfo:
        parse("x", payload)
    assert excinfo.value.code == code


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda d: d["info"].pop("teams"), "missing_required_field"),
        (lambda d: d["info"].update(dates=["2024-13-45"]), "invalid_date"),
        (lambda d: d["info"].update(teams=["India", "India"]), "invalid_teams"),
        (lambda d: d["meta"].update(data_version="2.0.0"), "unsupported_data_version"),
        (lambda d: d["info"].update(balls_per_over="6"), "invalid_field_type"),
        (
            lambda d: d["innings"][0]["overs"][0]["deliveries"][0].update(extras={"bonus": 1}),
            "unknown_extras_type",
        ),
        (
            lambda d: d["innings"][0]["overs"][0]["deliveries"][0]["runs"].update(batter=True),
            "invalid_field_type",
        ),
    ],
)
def test_invalid_records_are_rejected_with_a_code(change, code: str) -> None:
    with pytest.raises(MatchParseError) as excinfo:
        parse("1424761", derived("1424761", change))
    assert excinfo.value.code == code


# --- identity ---------------------------------------------------------------------------------


def test_register_loads_people_aliases_and_external_ids() -> None:
    register = load_register(
        FIXTURES / "register" / "people.csv", FIXTURES / "register" / "names.csv"
    )
    assert len(register.people) == FIXTURE_PEOPLE
    assert register.invalid_rows == []
    person = next(p for p in register.people.values() if p.external_ids.get("cricinfo"))
    assert person.unique_name
    alias_id, alias = register.variants[0]
    assert alias_id in register.candidates_for(alias)


def test_register_rejects_malformed_rows(tmp_path) -> None:
    people = tmp_path / "people.csv"
    people.write_text("identifier,name,unique_name\nZZZ,Bad,Bad\nabcdef12,Good,Good\n", "utf-8")
    names = tmp_path / "names.csv"
    names.write_text("identifier,name\nabcdef12,G Ood\nnot-an-id,X\n", "utf-8")
    register = load_register(people, names)
    assert list(register.people) == ["abcdef12"]
    assert register.invalid_rows == ["people.csv line 2", "names.csv line 3"]


def test_match_identities_map_names_to_ids() -> None:
    m = parse("1387604")
    ids = MatchIdentities(m.registry)
    batter = m.innings[0].deliveries[0].batter
    assert ids.resolve(batter, "batter") == m.registry[batter]
    with pytest.raises(UnmappedName) as excinfo:
        ids.resolve("Nobody Atall", "bowler")
    assert excinfo.value.role == "bowler"
    assert ids.resolve_optional(None) is None
    assert MatchIdentities({"A": "BAD"}).invalid_identifiers() == ["BAD"]
