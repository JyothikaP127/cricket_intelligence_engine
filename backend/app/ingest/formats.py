"""Classify a Cricsheet match into one of the supported formats (docs/data-sources.md §3).

Men's international matches: ``T20`` + ``international`` is a T20I; ``IT20`` (non-official
international T20) is excluded. The only club competition supported is the Indian Premier
League: ``T20`` + ``club`` with ``info.event.name`` exactly "Indian Premier League". Every other
club match is excluded.
"""

from app.ingest.sources import IPL_EVENT_NAME, MatchFormat

_MATCH_TYPES = {"Test": MatchFormat.TEST, "ODI": MatchFormat.ODI, "T20": MatchFormat.T20I}


def classify(
    match_type: str, team_type: str, gender: str, event_name: str | None = None
) -> tuple[MatchFormat | None, str]:
    """Return ``(format, "")`` for a supported match, or ``(None, reason)`` if excluded."""
    if gender != "male":
        return None, f"gender_{gender or 'missing'}"
    if team_type == "club":
        if match_type == "T20" and event_name == IPL_EVENT_NAME:
            return MatchFormat.IPL, ""
        return None, "team_type_club"  # every club competition except the IPL
    if team_type != "international":
        return None, f"team_type_{team_type or 'missing'}"
    fmt = _MATCH_TYPES.get(match_type)
    if fmt is None:
        return None, f"match_type_{match_type or 'missing'}"
    return fmt, ""


def parse_formats(values: list[str] | None) -> list[MatchFormat]:
    """Parse CLI format names (test, odi, t20i, ipl; case-insensitive). Empty → all formats."""
    if not values:
        return list(MatchFormat)
    aliases = {f.value.lower(): f for f in MatchFormat}
    result: list[MatchFormat] = []
    for value in values:
        for part in value.split(","):
            key = part.strip().lower()
            if not key:
                continue
            if key not in aliases:
                raise ValueError(f"Unknown format {part!r}; choose from test, odi, t20i, ipl")
            if aliases[key] not in result:
                result.append(aliases[key])
    return result or list(MatchFormat)
