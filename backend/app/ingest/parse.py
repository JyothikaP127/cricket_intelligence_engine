"""Parse one Cricsheet JSON match into plain dataclasses (names, not yet IDs).

Parsing is strict about structure (required fields and their types, per
https://cricsheet.org/format/json/) and lenient about optional fields, which become ``None``.
Nothing is defaulted to zero unless the source format defines absence as zero (extras types).
Source order is preserved everywhere.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from app.ingest.formats import classify
from app.ingest.sources import MatchFormat

EXTRAS_TYPES = ("wides", "noballs", "byes", "legbyes", "penalty")
OFFICIAL_ROLES = {
    "umpires": "umpire",
    "tv_umpires": "tv_umpire",
    "reserve_umpires": "reserve_umpire",
    "match_referees": "match_referee",
}


class MatchParseError(Exception):
    """The file is not a structurally valid Cricsheet match."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ParsedFielder:
    name: str | None
    substitute: bool


@dataclass
class ParsedWicket:
    kind: str
    player_out: str
    fielders: list[ParsedFielder]


@dataclass
class ParsedReplacement:
    kind: str  # 'match' | 'role'
    in_name: str
    out_name: str | None
    team: str | None
    role: str | None
    reason: str


@dataclass
class ParsedReview:
    by: str | None
    batter: str
    umpire: str | None
    decision: str
    review_type: str | None
    umpires_call: bool | None


@dataclass
class ParsedDelivery:
    sequence: int
    over_number: int
    ball_in_over: int
    ball_label: str | None
    batter: str
    bowler: str
    non_striker: str
    runs_batter: int
    runs_extras: int
    runs_total: int
    non_boundary: bool | None
    extras: dict[str, int]
    wickets: list[ParsedWicket]
    review: ParsedReview | None
    replacements: list[ParsedReplacement]

    @property
    def is_legal(self) -> bool:
        return not (self.extras.get("wides") or self.extras.get("noballs"))


@dataclass
class ParsedPowerplay:
    from_ball: Decimal
    to_ball: Decimal
    type: str


@dataclass
class ParsedInnings:
    number: int
    team: str
    is_super_over: bool
    declared: bool
    forfeited: bool
    target_runs: int | None
    target_overs: Decimal | None
    penalty_runs_pre: int | None
    penalty_runs_post: int | None
    miscounted_overs: dict[str, Any] | None
    powerplays: list[ParsedPowerplay]
    absent_hurt: list[str]
    deliveries: list[ParsedDelivery]
    over_numbers: list[int]  # in source order, for ordering validation


@dataclass
class ParsedMatch:
    source_match_id: str
    source_archive: str
    content_sha256: str
    data_version: str
    source_created: date | None
    source_revision: int | None

    match_type: str
    gender: str
    team_type: str
    format: MatchFormat | None
    excluded_reason: str
    match_type_number: int | None

    dates: list[date]
    season: str
    event_name: str | None
    event_sub_name: str | None
    event_match_number: int | None
    event_group: str | None
    event_stage: str | None

    venue: str | None
    city: str | None
    venue_registry_id: str | None

    teams: tuple[str, str]
    players: dict[str, list[str]]
    registry: dict[str, str]
    balls_per_over: int
    overs_limit: int | None

    toss_winner: str | None
    toss_decision: str | None
    toss_uncontested: bool | None

    outcome_winner: str | None
    outcome_result: str | None
    outcome_by_runs: int | None
    outcome_by_wickets: int | None
    outcome_by_innings: bool | None
    outcome_method: str | None
    outcome_eliminator: str | None
    outcome_bowl_out: str | None

    officials: dict[str, list[str]]  # role -> names
    player_of_match: list[str]
    source_missing: list[Any] | None
    source_extra: dict[str, Any] | None
    innings: list[ParsedInnings] = field(default_factory=list)

    @property
    def start_date(self) -> date:
        return self.dates[0]

    @property
    def end_date(self) -> date:
        return max(self.dates)


# --- small typed accessors -------------------------------------------------------------------


def _require(obj: dict[str, Any], key: str, kind: type | tuple[type, ...], where: str) -> Any:
    if key not in obj:
        raise MatchParseError("missing_required_field", f"{where}.{key} is missing")
    value = obj[key]
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise MatchParseError("invalid_field_type", f"{where}.{key} has an invalid type")
    return value


def _optional(obj: dict[str, Any], key: str, kind: type | tuple[type, ...], where: str) -> Any:
    if obj.get(key) is None:
        return None
    return _require(obj, key, kind, where)


def _int(obj: dict[str, Any], key: str, where: str, *, optional: bool = False) -> int | None:
    value = _optional(obj, key, int, where) if optional else _require(obj, key, int, where)
    if isinstance(value, bool):
        raise MatchParseError("invalid_field_type", f"{where}.{key} has an invalid type")
    return value


def _date(value: Any, where: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise MatchParseError("invalid_date", f"{where} is not a YYYY-MM-DD date") from None


def _decimal(value: Any, where: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MatchParseError("invalid_field_type", f"{where} is not a number")
    try:
        return Decimal(str(value))
    except InvalidOperation:  # pragma: no cover - str(float) is always valid
        raise MatchParseError("invalid_field_type", f"{where} is not a number") from None


def _text_list(value: Any, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise MatchParseError("invalid_field_type", f"{where} must be a list of names")
    return list(value)


# --- parsing ---------------------------------------------------------------------------------


def parse_match(raw: bytes, member_name: str, archive_name: str) -> ParsedMatch:
    source_match_id = member_name.removesuffix(".json")
    try:
        document = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MatchParseError("invalid_json", f"not valid JSON: {exc}") from None
    if not isinstance(document, dict):
        raise MatchParseError("invalid_structure", "top level is not an object")

    meta = _require(document, "meta", dict, "")
    info = _require(document, "info", dict, "")
    innings_raw = _require(document, "innings", list, "")

    data_version = _require(meta, "data_version", str, "meta")
    if not data_version.startswith("1."):
        raise MatchParseError(
            "unsupported_data_version", f"data_version {data_version} is not supported"
        )
    created = meta.get("created")
    source_created = _date(created, "meta.created") if created is not None else None

    match_type = _require(info, "match_type", str, "info")
    gender = _require(info, "gender", str, "info")
    team_type = _require(info, "team_type", str, "info")

    dates_raw = _require(info, "dates", list, "info")
    if not dates_raw:
        raise MatchParseError("missing_required_field", "info.dates is empty")
    dates = [_date(d, "info.dates[]") for d in dates_raw]

    teams = _text_list(_require(info, "teams", list, "info"), "info.teams")
    if len(teams) != 2 or teams[0] == teams[1]:
        raise MatchParseError("invalid_teams", "info.teams must name two different teams")

    players_raw = _require(info, "players", dict, "info")
    players = {
        team: _text_list(names, f"info.players.{team}") for team, names in players_raw.items()
    }

    registry_raw = _require(info, "registry", dict, "info")
    people = _require(registry_raw, "people", dict, "info.registry")
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in people.items()):
        raise MatchParseError("invalid_field_type", "info.registry.people must map names to IDs")

    venue = _optional(info, "venue", str, "info")
    venues_registry = registry_raw.get("venues") or {}
    venue_registry_id = venues_registry.get(venue) if isinstance(venues_registry, dict) else None

    event = _optional(info, "event", dict, "info") or {}
    fmt, excluded_reason = classify(match_type, team_type, gender, event.get("name"))
    group = event.get("group")
    toss = _optional(info, "toss", dict, "info") or {}
    outcome = _require(info, "outcome", dict, "info")
    by = _optional(outcome, "by", dict, "info.outcome") or {}
    officials_raw = _optional(info, "officials", dict, "info") or {}

    officials: dict[str, list[str]] = {}
    for key, role in OFFICIAL_ROLES.items():
        if key in officials_raw:
            officials[role] = _text_list(officials_raw[key], f"info.officials.{key}")

    source_extra = {k: info[k] for k in ("supersubs", "bowl_out") if info.get(k)}
    missing = info.get("missing")

    match = ParsedMatch(
        source_match_id=source_match_id,
        source_archive=archive_name,
        content_sha256=hashlib.sha256(raw).hexdigest(),
        data_version=data_version,
        source_created=source_created,
        source_revision=_int(meta, "revision", "meta", optional=True),
        match_type=match_type,
        gender=gender,
        team_type=team_type,
        format=fmt,
        excluded_reason=excluded_reason,
        match_type_number=_int(info, "match_type_number", "info", optional=True),
        dates=dates,
        season=str(_require(info, "season", (str, int), "info")),
        event_name=_optional(event, "name", str, "info.event"),
        event_sub_name=_optional(event, "sub_name", str, "info.event"),
        event_match_number=_int(event, "match_number", "info.event", optional=True),
        # group is a string or an integer in the source; stored as text.
        event_group=None if group is None else str(group),
        event_stage=_optional(event, "stage", str, "info.event"),
        venue=venue,
        city=_optional(info, "city", str, "info"),
        venue_registry_id=venue_registry_id,
        teams=(teams[0], teams[1]),
        players=players,
        registry=dict(people),
        balls_per_over=_int(info, "balls_per_over", "info"),
        overs_limit=_int(info, "overs", "info", optional=True),
        toss_winner=_optional(toss, "winner", str, "info.toss"),
        toss_decision=_optional(toss, "decision", str, "info.toss"),
        toss_uncontested=_optional(toss, "uncontested", bool, "info.toss"),
        outcome_winner=_optional(outcome, "winner", str, "info.outcome"),
        outcome_result=_optional(outcome, "result", str, "info.outcome"),
        outcome_by_runs=_int(by, "runs", "info.outcome.by", optional=True),
        outcome_by_wickets=_int(by, "wickets", "info.outcome.by", optional=True),
        outcome_by_innings=True if by.get("innings") else None,
        outcome_method=_optional(outcome, "method", str, "info.outcome"),
        outcome_eliminator=_optional(outcome, "eliminator", str, "info.outcome"),
        outcome_bowl_out=_optional(outcome, "bowl_out", str, "info.outcome"),
        officials=officials,
        player_of_match=_text_list(info.get("player_of_match") or [], "info.player_of_match"),
        source_missing=missing if isinstance(missing, list) and missing else None,
        source_extra=source_extra or None,
    )
    match.innings = [
        _parse_innings(raw_innings, number)
        for number, raw_innings in enumerate(innings_raw, start=1)
    ]
    return match


def _parse_innings(raw: Any, number: int) -> ParsedInnings:
    where = f"innings[{number - 1}]"
    if not isinstance(raw, dict):
        raise MatchParseError("invalid_structure", f"{where} is not an object")
    target = _optional(raw, "target", dict, where) or {}
    penalty = _optional(raw, "penalty_runs", dict, where) or {}
    powerplays = []
    for i, pp in enumerate(_optional(raw, "powerplays", list, where) or []):
        if not isinstance(pp, dict):
            raise MatchParseError("invalid_structure", f"{where}.powerplays[{i}] is not an object")
        powerplays.append(
            ParsedPowerplay(
                from_ball=_decimal(pp.get("from"), f"{where}.powerplays[{i}].from"),
                to_ball=_decimal(pp.get("to"), f"{where}.powerplays[{i}].to"),
                type=_require(pp, "type", str, f"{where}.powerplays[{i}]"),
            )
        )

    deliveries: list[ParsedDelivery] = []
    over_numbers: list[int] = []
    sequence = 0
    for o_index, over in enumerate(_optional(raw, "overs", list, where) or []):
        o_where = f"{where}.overs[{o_index}]"
        if not isinstance(over, dict):
            raise MatchParseError("invalid_structure", f"{o_where} is not an object")
        over_number = _int(over, "over", o_where)
        if over_number < 0:
            raise MatchParseError("invalid_value", f"{o_where}.over is negative")
        over_numbers.append(over_number)
        for b_index, delivery in enumerate(_require(over, "deliveries", list, o_where), start=1):
            sequence += 1
            deliveries.append(
                _parse_delivery(delivery, sequence, over_number, b_index, f"{o_where}.deliveries")
            )

    target_overs = target.get("overs")
    return ParsedInnings(
        number=number,
        team=_require(raw, "team", str, where),
        is_super_over=bool(raw.get("super_over")),
        declared=bool(raw.get("declared")),
        forfeited=bool(raw.get("forfeited")),
        target_runs=_int(target, "runs", f"{where}.target", optional=True),
        target_overs=None if target_overs is None else _decimal(target_overs, f"{where}.target"),
        penalty_runs_pre=_int(penalty, "pre", f"{where}.penalty_runs", optional=True),
        penalty_runs_post=_int(penalty, "post", f"{where}.penalty_runs", optional=True),
        miscounted_overs=_optional(raw, "miscounted_overs", dict, where),
        powerplays=powerplays,
        absent_hurt=_text_list(raw.get("absent_hurt") or [], f"{where}.absent_hurt"),
        deliveries=deliveries,
        over_numbers=over_numbers,
    )


def _parse_delivery(
    raw: Any, sequence: int, over_number: int, ball_in_over: int, where: str
) -> ParsedDelivery:
    if not isinstance(raw, dict):
        raise MatchParseError("invalid_structure", f"{where} entry is not an object")
    runs = _require(raw, "runs", dict, where)
    extras_raw = _optional(raw, "extras", dict, where) or {}
    unknown = set(extras_raw) - set(EXTRAS_TYPES)
    if unknown:
        raise MatchParseError(
            "unknown_extras_type", f"{where} has unknown extras {sorted(unknown)}"
        )
    extras = {k: _int(extras_raw, k, f"{where}.extras") for k in extras_raw}

    wickets = []
    for w_index, w in enumerate(_optional(raw, "wickets", list, where) or []):
        w_where = f"{where}.wickets[{w_index}]"
        if not isinstance(w, dict):
            raise MatchParseError("invalid_structure", f"{w_where} is not an object")
        fielders = []
        for f in _optional(w, "fielders", list, w_where) or []:
            if not isinstance(f, dict):
                raise MatchParseError("invalid_structure", f"{w_where}.fielders entry invalid")
            fielders.append(
                ParsedFielder(
                    name=_optional(f, "name", str, f"{w_where}.fielders"),
                    substitute=bool(f.get("substitute")),
                )
            )
        wickets.append(
            ParsedWicket(
                kind=_require(w, "kind", str, w_where),
                player_out=_require(w, "player_out", str, w_where),
                fielders=fielders,
            )
        )

    review = None
    if (r := _optional(raw, "review", dict, where)) is not None:
        review = ParsedReview(
            by=_optional(r, "by", str, f"{where}.review"),
            batter=_require(r, "batter", str, f"{where}.review"),
            umpire=_optional(r, "umpire", str, f"{where}.review"),
            decision=_require(r, "decision", str, f"{where}.review"),
            review_type=_optional(r, "type", str, f"{where}.review"),
            umpires_call=_optional(r, "umpires_call", bool, f"{where}.review"),
        )

    replacements = []
    for kind, entries in (_optional(raw, "replacements", dict, where) or {}).items():
        if kind not in ("match", "role") or not isinstance(entries, list):
            raise MatchParseError("invalid_structure", f"{where}.replacements.{kind} is invalid")
        for entry in entries:
            if not isinstance(entry, dict):
                raise MatchParseError("invalid_structure", f"{where}.replacements entry invalid")
            replacements.append(
                ParsedReplacement(
                    kind=kind,
                    in_name=_require(entry, "in", str, f"{where}.replacements"),
                    out_name=_optional(entry, "out", str, f"{where}.replacements"),
                    team=_optional(entry, "team", str, f"{where}.replacements"),
                    role=_optional(entry, "role", str, f"{where}.replacements"),
                    reason=_require(entry, "reason", str, f"{where}.replacements"),
                )
            )

    non_boundary = runs.get("non_boundary")
    return ParsedDelivery(
        sequence=sequence,
        over_number=over_number,
        ball_in_over=ball_in_over,
        ball_label=_optional(raw, "actual_delivery", str, where),
        batter=_require(raw, "batter", str, where),
        bowler=_require(raw, "bowler", str, where),
        non_striker=_require(raw, "non_striker", str, where),
        runs_batter=_int(runs, "batter", f"{where}.runs"),
        runs_extras=_int(runs, "extras", f"{where}.runs"),
        runs_total=_int(runs, "total", f"{where}.runs"),
        non_boundary=bool(non_boundary) if non_boundary is not None else None,
        extras=extras,
        wickets=wickets,
        review=review,
        replacements=replacements,
    )
