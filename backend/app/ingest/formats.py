"""Classify a Cricsheet match into one of the supported formats (docs/data-sources.md §3).

Only men's international matches are supported. ``T20`` + ``international`` is a T20I;
``IT20`` (non-official international T20) and every ``club`` match are excluded.
"""

from app.ingest.sources import MatchFormat

_MATCH_TYPES = {"Test": MatchFormat.TEST, "ODI": MatchFormat.ODI, "T20": MatchFormat.T20I}


def classify(match_type: str, team_type: str, gender: str) -> tuple[MatchFormat | None, str]:
    """Return ``(format, "")`` for a supported match, or ``(None, reason)`` if excluded."""
    if gender != "male":
        return None, f"gender_{gender or 'missing'}"
    if team_type != "international":
        return None, f"team_type_{team_type or 'missing'}"
    fmt = _MATCH_TYPES.get(match_type)
    if fmt is None:
        return None, f"match_type_{match_type or 'missing'}"
    return fmt, ""


def parse_formats(values: list[str] | None) -> list[MatchFormat]:
    """Parse CLI format names (test, odi, t20i; case-insensitive). Empty → all formats."""
    if not values:
        return list(MatchFormat)
    aliases = {"test": MatchFormat.TEST, "odi": MatchFormat.ODI, "t20i": MatchFormat.T20I}
    result: list[MatchFormat] = []
    for value in values:
        for part in value.split(","):
            key = part.strip().lower()
            if not key:
                continue
            if key not in aliases:
                raise ValueError(f"Unknown format {part!r}; choose from test, odi, t20i")
            if aliases[key] not in result:
                result.append(aliases[key])
    return result or list(MatchFormat)
