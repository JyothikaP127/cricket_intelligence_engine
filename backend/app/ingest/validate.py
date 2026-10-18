"""Data-quality checks for a parsed match (source schema + cricket rules).

- ``error``: the match cannot be stored faithfully (e.g. a name with no registry ID, a team that
  is not in the match). The match is rejected; nothing is guessed.
- ``warning``: the match is stored exactly as supplied but flagged as suspicious (e.g. an over
  with seven legal balls, batter runs above six, runs that do not add up).

Validation never modifies data.
"""

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Literal

from app.ingest.identity import MatchIdentities
from app.ingest.parse import ParsedMatch
from app.ingest.sources import MatchFormat

Severity = Literal["error", "warning"]

# Kinds listed at https://cricsheet.org/format/json/ (2026-10-16). Others are accepted but flagged.
DOCUMENTED_WICKET_KINDS = {
    "bowled",
    "caught",
    "caught and bowled",
    "lbw",
    "stumped",
    "run out",
    "retired hurt",
    "hit wicket",
    "obstructing the field",
    "hit the ball twice",
    "handled the ball",
    "timed out",
}
# Dismissals that do not count towards "all out" in the ten-wicket check.
NOT_TEAM_WICKETS = {"retired hurt", "retired not out"}
MAX_REGULAR_INNINGS = {
    MatchFormat.TEST: 4,
    MatchFormat.ODI: 2,
    MatchFormat.T20I: 2,
    MatchFormat.IPL: 2,
}
STANDARD_OVERS = {MatchFormat.ODI: 50, MatchFormat.T20I: 20, MatchFormat.IPL: 20}
OPTIONAL_METADATA = ("venue", "city", "event_name", "match_type_number", "toss_winner")
TOSS_DECISIONS = {"bat", "field"}
RESULTS = {"draw", "tie", "no result"}


@dataclass
class Issue:
    severity: Severity
    code: str
    message: str
    source_match_id: str | None = None
    source_file: str | None = None
    context: dict[str, Any] | None = None


@dataclass
class ValidationResult:
    issues: list[Issue] = field(default_factory=list)
    missing_optional: list[str] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(i.severity == "error" for i in self.issues)


def validate_match(
    match: ParsedMatch, archive_format: MatchFormat | None = None
) -> ValidationResult:
    result = ValidationResult()
    file = f"{match.source_archive}:{match.source_match_id}.json"

    def add(severity: Severity, code: str, message: str, **context: Any) -> None:
        result.issues.append(
            Issue(severity, code, message, match.source_match_id, file, context or None)
        )

    identities = MatchIdentities(match.registry)
    teams = set(match.teams)

    # --- metadata ---------------------------------------------------------------------------
    if archive_format is not None and match.format is not None and match.format != archive_format:
        add(
            "warning",
            "archive_format_mismatch",
            f"{match.format} match found in the {archive_format} archive",
        )
    if bad_ids := identities.invalid_identifiers():
        add("error", "invalid_registry_identifier", "registry contains malformed IDs", ids=bad_ids)
    if match.dates != sorted(match.dates) or len(set(match.dates)) != len(match.dates):
        add("warning", "dates_not_ordered", "info.dates is not strictly ascending")
    if match.balls_per_over != 6:
        add("warning", "unusual_balls_per_over", f"balls_per_over is {match.balls_per_over}")
    if match.format == MatchFormat.TEST and match.overs_limit is not None:
        add("warning", "test_with_overs_limit", f"Test match has overs={match.overs_limit}")
    standard = STANDARD_OVERS.get(match.format) if match.format else None
    if standard is not None and match.overs_limit is not None and match.overs_limit > standard:
        # e.g. eight 2025-26 T20Is say overs=50 but were played (and targeted) over 20 overs.
        add(
            "warning",
            "overs_limit_above_format_standard",
            f"{match.format} with overs={match.overs_limit} (standard {standard})",
        )
    if (
        match.format in (MatchFormat.ODI, MatchFormat.T20I, MatchFormat.IPL)
        and match.overs_limit is None
    ):
        result.missing_optional.append("overs")
    for name in OPTIONAL_METADATA:
        if getattr(match, name) is None:
            result.missing_optional.append(name)
    if not match.officials.get("umpire"):
        result.missing_optional.append("umpires")
    if not match.player_of_match:
        result.missing_optional.append("player_of_match")

    for label, team in (
        ("toss winner", match.toss_winner),
        ("outcome winner", match.outcome_winner),
        ("super-over eliminator", match.outcome_eliminator),
        ("bowl-out winner", match.outcome_bowl_out),
    ):
        if team is not None and team not in teams:
            add("error", "unknown_team", f"{label} {team!r} is not one of the match teams")
    if match.toss_decision is not None and match.toss_decision not in TOSS_DECISIONS:
        add("error", "invalid_toss_decision", f"toss decision {match.toss_decision!r}")
    if match.outcome_winner is None and match.outcome_result is None:
        add("warning", "outcome_without_result", "outcome has neither a winner nor a result")
    if match.outcome_result is not None and match.outcome_result not in RESULTS:
        add("warning", "unknown_result", f"outcome result {match.outcome_result!r}")

    # --- players ----------------------------------------------------------------------------
    for team, names in match.players.items():
        if team not in teams:
            add("error", "unknown_team", f"players listed for unknown team {team!r}")
        for name in names:
            if name not in match.registry:
                add(
                    "error",
                    "unmapped_player",
                    f"player {name!r} is not in the registry",
                    name=name,
                    role="player",
                )
        if len(names) != len(set(names)):
            add("error", "duplicate_player", f"{team} lists a player twice")
    listed = [n for names in match.players.values() for n in names]
    if len(listed) != len(set(listed)):
        add("error", "player_in_both_teams", "a player is listed for both teams")
    for role, names in match.officials.items():
        for name in names:
            if name not in match.registry:
                add(
                    "warning", "unmapped_official", f"{role} {name!r} has no registry ID", name=name
                )
    for name in match.player_of_match:
        if name not in match.registry:
            add(
                "warning",
                "unmapped_award",
                f"player of the match {name!r} has no registry ID",
                name=name,
            )

    # --- innings ----------------------------------------------------------------------------
    if not match.innings:
        add("warning", "no_innings", "match has no innings (e.g. abandoned without a ball bowled)")
    regular = [i for i in match.innings if not i.is_super_over]
    if match.format and len(regular) > MAX_REGULAR_INNINGS[match.format]:
        add("warning", "too_many_innings", f"{len(regular)} regular innings in a {match.format}")
    seen_super = False
    for innings in match.innings:
        if innings.is_super_over:
            seen_super = True
        elif seen_super:
            add("warning", "innings_after_super_over", f"innings {innings.number} after super over")
        _validate_innings(match, innings, identities, add)
    return result


def _validate_innings(match: ParsedMatch, innings, identities: MatchIdentities, add) -> None:
    n = innings.number
    if innings.team not in match.teams:
        add("error", "unknown_team", f"innings {n} batting team {innings.team!r} is unknown")
        return
    batting_players = set(match.players.get(innings.team, []))
    other = match.teams[1] if innings.team == match.teams[0] else match.teams[0]
    bowling_players = set(match.players.get(other, []))

    if len(innings.over_numbers) != len(set(innings.over_numbers)):
        add("error", "duplicate_over", f"innings {n} repeats an over number")
    elif innings.over_numbers != sorted(innings.over_numbers):
        add("warning", "over_order", f"innings {n} overs are not in ascending order")
    for name in innings.absent_hurt:
        if name not in match.registry:
            add(
                "error",
                "unmapped_player",
                f"absent-hurt {name!r} not in registry",
                name=name,
                role="absent_hurt",
            )

    miscounted = {str(k) for k in (innings.miscounted_overs or {})}
    legal_by_over: Counter[int] = Counter()
    team_wickets = 0
    unmapped_reported: set[tuple[str, str]] = set()

    for d in innings.deliveries:
        where = {"innings": n, "over": d.over_number, "ball": d.ball_in_over}
        for role, name in (
            ("batter", d.batter),
            ("bowler", d.bowler),
            ("non_striker", d.non_striker),
        ):
            if name not in match.registry and (role, name) not in unmapped_reported:
                unmapped_reported.add((role, name))
                add(
                    "error",
                    "unmapped_player",
                    f"{role} {name!r} is not in the registry",
                    name=name,
                    role=role,
                    **where,
                )
        if d.is_legal:
            legal_by_over[d.over_number] += 1
        if d.runs_batter + d.runs_extras != d.runs_total:
            add("warning", "runs_total_mismatch", "batter + extras != total", **where)
        if sum(d.extras.values()) != d.runs_extras:
            add("warning", "extras_sum_mismatch", "extras breakdown != runs.extras", **where)
        if d.runs_batter > 6:
            add(
                "warning",
                "batter_runs_above_six",
                f"batter scored {d.runs_batter} off one ball",
                **where,
            )
        if d.batter == d.non_striker or d.batter == d.bowler:
            add("warning", "same_player_two_roles", "batter equals non-striker or bowler", **where)
        if batting_players and d.batter not in batting_players:
            add(
                "warning",
                "batter_not_in_team",
                f"{d.batter!r} not listed for {innings.team}",
                **where,
            )
        if bowling_players and d.bowler not in bowling_players:
            add("warning", "bowler_not_in_team", f"{d.bowler!r} not listed for {other}", **where)
        if (
            match.overs_limit is not None
            and not innings.is_super_over
            and d.over_number >= match.overs_limit
        ):
            add(
                "warning",
                "over_beyond_limit",
                f"over {d.over_number + 1} exceeds the {match.overs_limit}-over limit",
                **where,
            )
        if len(d.wickets) > 1:
            add(
                "warning",
                "multiple_wickets_one_ball",
                f"{len(d.wickets)} wickets on one ball",
                **where,
            )
        for w in d.wickets:
            if w.player_out not in match.registry:
                add(
                    "error",
                    "unmapped_player",
                    f"player out {w.player_out!r} not in registry",
                    name=w.player_out,
                    role="player_out",
                    **where,
                )
            if w.kind not in DOCUMENTED_WICKET_KINDS:
                add("warning", "undocumented_wicket_kind", f"wicket kind {w.kind!r}", **where)
            if w.kind not in NOT_TEAM_WICKETS:
                team_wickets += 1
            if w.player_out not in (d.batter, d.non_striker):
                add(
                    "warning",
                    "player_out_not_at_crease",
                    f"{w.player_out!r} ({w.kind}) was neither batter nor non-striker",
                    **where,
                )
            for f in w.fielders:
                if f.name is None and not f.substitute:
                    add("error", "fielder_without_name", "fielder has no name", **where)
                elif f.name is not None and f.name not in match.registry:
                    if f.substitute:
                        add(
                            "warning",
                            "unmapped_substitute_fielder",
                            f"substitute fielder {f.name!r} has no registry ID",
                            **where,
                        )
                    else:
                        add(
                            "error",
                            "unmapped_player",
                            f"fielder {f.name!r} not in registry",
                            name=f.name,
                            role="fielder",
                            **where,
                        )
        for r in d.replacements:
            for name in (r.in_name, r.out_name):
                if name is not None and name not in match.registry:
                    add(
                        "warning",
                        "unmapped_replacement",
                        f"replacement {name!r} has no ID",
                        **where,
                    )
            if r.team is not None and r.team not in match.teams:
                add("error", "unknown_team", f"replacement team {r.team!r} unknown", **where)
        if d.review is not None and d.review.by is not None and d.review.by not in match.teams:
            add("error", "unknown_team", f"review by unknown team {d.review.by!r}", **where)

    for over, legal in legal_by_over.items():
        if legal > match.balls_per_over and str(over) not in miscounted:
            add(
                "warning",
                "over_too_many_legal_balls",
                f"innings {n} over {over + 1} has {legal} legal balls",
                innings=n,
                over=over,
            )
    if team_wickets > 10:
        add(
            "warning", "more_than_ten_wickets", f"innings {n} has {team_wickets} wickets", innings=n
        )
