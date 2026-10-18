"""Scoring rules shared by every statistic (see docs/statistics-definitions.md).

These follow the Laws of Cricket and Cricsheet's delivery semantics:
- ``runs_batter`` are runs credited to the batter (including runs off a no-ball they hit);
- ``wides`` already includes any runs run or boundaries off the wide;
- ``noballs`` is the no-ball penalty only (runs off the bat are in ``runs_batter``; byes or
  leg-byes off a no-ball are in ``byes`` / ``legbyes``).
"""

from app.ingest.sources import MatchFormat

# Dismissal kinds after which the batter is NOT out (Law 25.4.2: retiring through illness or
# injury). Cricsheet records this as "retired hurt", and in newer files also as
# "retired not out".
NOT_OUT_KINDS = frozenset({"retired hurt", "retired not out"})

# Dismissals credited to the bowler (Laws 32-39 except run out, obstruction, timed out, handled
# ball / hit the ball twice). Stumped and hit wicket off a wide are still credited (Law 21.9).
BOWLER_CREDITED_KINDS = frozenset(
    {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}
)

# Out, but not credited to the bowler. "retired out" (Law 25.4.3: retiring without the umpire's
# consent for a reason other than injury/illness) is recorded as a dismissal.
NOT_CREDITED_DISMISSALS = frozenset(
    {
        "run out",
        "retired out",
        "obstructing the field",
        "handled the ball",
        "hit the ball twice",
        "timed out",
    }
)

KNOWN_KINDS = NOT_OUT_KINDS | BOWLER_CREDITED_KINDS | NOT_CREDITED_DISMISSALS

# Limited-overs innings phases by over number (1-based, inclusive). These are fixed over ranges,
# not the powerplays actually recorded for a match. Tests have no phase split.
PHASES: dict[MatchFormat, tuple[tuple[str, int, int], ...]] = {
    MatchFormat.T20I: (("powerplay", 1, 6), ("middle", 7, 15), ("death", 16, 20)),
    MatchFormat.IPL: (("powerplay", 1, 6), ("middle", 7, 15), ("death", 16, 20)),
    MatchFormat.ODI: (("powerplay", 1, 10), ("middle", 11, 40), ("death", 41, 50)),
}
PHASE_NAMES = ("powerplay", "middle", "death")


def is_dismissal(kind: str) -> bool:
    """True if this wicket kind puts the batter out (unknown kinds count as out)."""
    return kind not in NOT_OUT_KINDS


def is_credited_to_bowler(kind: str) -> bool:
    return kind in BOWLER_CREDITED_KINDS


def phase_for(fmt: MatchFormat | str, over_number: int) -> str | None:
    """Phase for a 0-based ``over_number``; ``None`` for Tests or overs outside the ranges."""
    ranges = PHASES.get(MatchFormat(fmt))
    if ranges is None:
        return None
    over = over_number + 1
    for name, first, last in ranges:
        if first <= over <= last:
            return name
    return None


def format_overs(legal_balls: int, balls_per_over: int = 6) -> str:
    """Cricket notation: 27 legal balls -> '4.3'."""
    return f"{legal_balls // balls_per_over}.{legal_balls % balls_per_over}"


def ratio(numerator: float, denominator: float, scale: float = 1.0) -> float | None:
    """``scale * numerator / denominator``, or ``None`` when the denominator is zero."""
    if not denominator:
        return None
    return scale * numerator / denominator
