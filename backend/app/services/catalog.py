"""Read-only lookups that are not statistics: player search and profiles, teams, venues, match
search, and dataset coverage. Each function issues a fixed, small number of queries.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import Connection, and_, func, or_, select, text
from sqlalchemy.orm import aliased

from app.ingest.sources import INTERNATIONAL_FORMATS
from app.models import (
    ImportRun,
    Match,
    MatchPlayer,
    Person,
    PersonAlias,
    PersonIdentifier,
    Team,
    Venue,
)

PERSON_ID = re.compile(r"[0-9a-f]{8}")


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# --- players -----------------------------------------------------------------------------------


@dataclass
class PlayerHit:
    id: str
    name: str
    unique_name: str
    matched_on: str  # 'id' | 'identifier' | 'alias'
    matched_value: str
    match_quality: str  # exact | prefix | contains
    formats: list[str]
    matches: int
    last_match_date: date | None


_SEARCH_SQL = text(
    """
    WITH candidates AS (
        SELECT p.id AS person_id, 0 AS rank, 'id' AS matched_on, p.id AS matched_value
          FROM people p WHERE p.id = :lower_q
        UNION ALL
        SELECT pi.person_id, 0, 'identifier', pi.source || ':' || pi.external_id
          FROM person_identifiers pi WHERE pi.external_id = :q
        UNION ALL
        SELECT a.person_id,
               CASE WHEN lower(a.alias) = :lower_q THEN 1
                    WHEN lower(a.alias) LIKE :prefix ESCAPE '\\' THEN 2
                    WHEN lower(a.alias) LIKE :word_prefix ESCAPE '\\' THEN 3
                    ELSE 4 END,
               'alias', a.alias
          FROM person_aliases a WHERE lower(a.alias) LIKE :contains ESCAPE '\\'
    ),
    best AS (
        SELECT DISTINCT ON (person_id) person_id, rank, matched_on, matched_value
          FROM candidates ORDER BY person_id, rank, matched_value
    ),
    scored AS (
        SELECT b.*, p.name, coalesce(p.unique_name, p.name) AS unique_name,
               count(DISTINCT mp.match_id) AS matches,
               max(m.start_date) AS last_match_date,
               coalesce(array_agg(DISTINCT m.format) FILTER (WHERE m.format IS NOT NULL),
                        '{}') AS formats
          FROM best b
          JOIN people p ON p.id = b.person_id
          LEFT JOIN match_players mp ON mp.person_id = b.person_id
          LEFT JOIN matches m ON m.id = mp.match_id
         GROUP BY b.person_id, b.rank, b.matched_on, b.matched_value, p.name, p.unique_name
    )
    SELECT *, count(*) OVER () AS total FROM scored
     WHERE NOT :played_only OR matches > 0
     ORDER BY rank, matches DESC, unique_name, person_id
     LIMIT :limit OFFSET :offset
    """
)
_QUALITY = {0: "exact", 1: "exact", 2: "prefix", 3: "prefix", 4: "contains"}


def _search_params(term: str, played_only: bool, limit: int, offset: int) -> dict:
    lower = term.lower()
    escaped = _like_escape(lower)
    return {
        "q": term,
        "lower_q": lower,
        "prefix": f"{escaped}%",
        "word_prefix": f"% {escaped}%",
        "contains": f"%{escaped}%",
        "played_only": played_only,
        "limit": limit,
        "offset": offset,
    }


def search_players(
    conn: Connection, q: str, *, limit: int, offset: int, played_only: bool = True
) -> tuple[list[PlayerHit], int]:
    """Search by Cricsheet ID, external identifier (e.g. Cricinfo ID), name or alias.

    Ranking: exact ID/identifier/name, then name prefix, then word prefix, then substring; ties
    by number of imported matches. Names are never used as identity: every hit has its ID.
    """
    term = q.strip()
    rows = conn.execute(_SEARCH_SQL, _search_params(term, played_only, limit, offset)).all()
    if rows:
        total = rows[0].total
    elif offset:  # page beyond the results: count without paging
        first = conn.execute(_SEARCH_SQL, _search_params(term, played_only, 1, 0)).all()
        total = first[0].total if first else 0
    else:
        total = 0
    hits = [
        PlayerHit(
            r.person_id,
            r.name,
            r.unique_name,
            r.matched_on,
            r.matched_value,
            _QUALITY[r.rank],
            sorted(r.formats, key=lambda f: FORMAT_ORDER.get(f, 9)),
            r.matches,
            r.last_match_date,
        )
        for r in rows
    ]
    return hits, total


FORMAT_ORDER = {"TEST": 0, "ODI": 1, "T20I": 2, "IPL": 3}


def format_rank(fmt: str) -> int:
    """Sort key: Test, ODI, T20I, then IPL."""
    return FORMAT_ORDER.get(fmt, 9)


def season_label(fmt: str, season: str, start_date: date) -> str:
    """Season shown to users. IPL seasons are named by the year they were played: Cricsheet
    labels three of them "2007/08", "2009/10" and "2020/21" (stored unchanged), but each IPL
    season falls within one calendar year. Other formats show Cricsheet's label."""
    return str(start_date.year) if fmt == "IPL" else season


@dataclass
class FormatAppearance:
    format: str
    matches: int
    first_match_date: date
    last_match_date: date
    teams: list[str]
    team_refs: list[tuple[int, str]] = field(default_factory=list)


@dataclass
class PlayerProfile:
    id: str
    name: str
    unique_name: str
    in_register: bool
    aliases: list[str]
    identifiers: dict[str, str]
    formats: list[FormatAppearance] = field(default_factory=list)


def player_profile(conn: Connection, person_id: str) -> PlayerProfile | None:
    person = conn.execute(
        select(Person.id, Person.name, Person.unique_name, Person.in_register).where(
            Person.id == person_id
        )
    ).one_or_none()
    if person is None:
        return None
    aliases = sorted(
        set(
            conn.execute(
                select(PersonAlias.alias).where(PersonAlias.person_id == person_id)
            ).scalars()
        )
        - {person.unique_name or person.name}
    )
    identifiers = dict(
        conn.execute(
            select(PersonIdentifier.source, PersonIdentifier.external_id)
            .where(PersonIdentifier.person_id == person_id)
            .order_by(PersonIdentifier.source)
        ).all()
    )
    rows = conn.execute(
        select(
            Match.format,
            func.count(func.distinct(Match.id)),
            func.min(Match.start_date),
            func.max(Match.start_date),
            func.array_agg(func.distinct(Team.name)),
        )
        .join(MatchPlayer, MatchPlayer.match_id == Match.id)
        .join(Team, Team.id == MatchPlayer.team_id)
        .where(MatchPlayer.person_id == person_id)
        .group_by(Match.format)
    ).all()
    order = FORMAT_ORDER
    team_rows = conn.execute(
        select(Match.format, Team.id, Team.name)
        .distinct()
        .join(MatchPlayer, MatchPlayer.match_id == Match.id)
        .join(Team, Team.id == MatchPlayer.team_id)
        .where(MatchPlayer.person_id == person_id)
        .order_by(Match.format, Team.name, Team.id)
    ).all()
    refs: dict[str, list[tuple[int, str]]] = {}
    for fmt, team_id, team_name in team_rows:
        refs.setdefault(fmt, []).append((team_id, team_name))
    formats = sorted(
        (FormatAppearance(r[0], r[1], r[2], r[3], sorted(r[4]), refs.get(r[0], [])) for r in rows),
        key=lambda f: order.get(f.format, 9),
    )
    return PlayerProfile(
        person.id,
        person.name,
        person.unique_name or person.name,
        person.in_register,
        aliases,
        identifiers,
        formats,
    )


# --- teams and venues ----------------------------------------------------------------------------


def teams(
    conn: Connection, q: str | None, *, limit: int, offset: int, fmt: str | None = None
) -> tuple[list[dict], int]:
    """Teams with match counts; ``fmt`` keeps teams with matches in that format (counted
    in that format only)."""
    join_on = or_(Match.team1_id == Team.id, Match.team2_id == Team.id)
    if fmt is not None:
        join_on = and_(join_on, Match.format == fmt)
    counts = (
        select(
            Team.id,
            Team.name,
            func.count(Match.id).label("matches"),
            func.array_agg(func.distinct(Match.format)).label("formats"),
        )
        .join(Match, join_on, isouter=fmt is None)
        .group_by(Team.id)
    )
    if q:
        counts = counts.where(
            func.lower(Team.name).like(f"%{_like_escape(q.lower())}%", escape="\\")
        )
    sub = counts.subquery()
    total = conn.execute(select(func.count()).select_from(sub)).scalar_one()
    rows = conn.execute(
        select(sub).order_by(sub.c.name, sub.c.id).limit(limit).offset(offset)
    ).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "matches": r.matches,
            "formats": sorted((f for f in r.formats if f), key=format_rank),
        }
        for r in rows
    ], total


def venues(conn: Connection, q: str | None, *, limit: int, offset: int) -> tuple[list[dict], int]:
    stmt = (
        select(
            Venue.id,
            Venue.name,
            Venue.city,
            Venue.cricsheet_id,
            func.count(Match.id).label("matches"),
        )
        .join(Match, Match.venue_id == Venue.id, isouter=True)
        .group_by(Venue.id)
    )
    if q:
        pattern = f"%{_like_escape(q.lower())}%"
        stmt = stmt.where(
            or_(
                func.lower(Venue.name).like(pattern, escape="\\"),
                func.lower(Venue.city).like(pattern, escape="\\"),
            )
        )
    sub = stmt.subquery()
    total = conn.execute(select(func.count()).select_from(sub)).scalar_one()
    rows = conn.execute(
        select(sub).order_by(sub.c.name, sub.c.city, sub.c.id).limit(limit).offset(offset)
    ).all()
    return [dict(r._mapping) for r in rows], total


def team_names(conn: Connection, ids: set[int]) -> dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return dict(conn.execute(select(Team.id, Team.name).where(Team.id.in_(ids))).all())


def venue_names(conn: Connection, ids: set[int]) -> dict[int, dict]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    rows = conn.execute(select(Venue.id, Venue.name, Venue.city).where(Venue.id.in_(ids))).all()
    return {r.id: {"id": r.id, "name": r.name, "city": r.city} for r in rows}


def team_exists(conn: Connection, team_id: int) -> bool:
    return conn.execute(select(Team.id).where(Team.id == team_id)).first() is not None


def venue_exists(conn: Connection, venue_id: int) -> bool:
    return conn.execute(select(Venue.id).where(Venue.id == venue_id)).first() is not None


# --- matches -------------------------------------------------------------------------------------


@dataclass
class MatchFilter:
    formats: list[str]
    date_from: date | None = None
    date_to: date | None = None
    team_id: int | None = None
    venue_id: int | None = None
    season: str | None = None
    newest_first: bool = True


def _match_conditions(f: MatchFilter) -> list:
    conditions = [Match.format.in_(f.formats)]
    if f.date_from is not None:
        conditions.append(Match.start_date >= f.date_from)
    if f.date_to is not None:
        conditions.append(Match.start_date <= f.date_to)
    if f.team_id is not None:
        conditions.append(or_(Match.team1_id == f.team_id, Match.team2_id == f.team_id))
    if f.venue_id is not None:
        conditions.append(Match.venue_id == f.venue_id)
    if f.season is not None:
        conditions.append(Match.season == f.season)
    return conditions


def match_rows(conn: Connection, f: MatchFilter, *, limit: int, offset: int) -> tuple[list, int]:
    """Matches ordered by start date then ID (stable), with team and venue names."""
    t1, t2 = aliased(Team), aliased(Team)
    conditions = _match_conditions(f)
    total = conn.execute(select(func.count()).select_from(Match).where(*conditions)).scalar_one()
    order = (
        (Match.start_date.desc(), Match.id.desc())
        if f.newest_first
        else (Match.start_date.asc(), Match.id.asc())
    )
    rows = conn.execute(
        select(
            Match.__table__,
            t1.name.label("team1_name"),
            t2.name.label("team2_name"),
            Venue.name.label("venue_label"),
            Venue.city.label("venue_city"),
        )
        .join(t1, t1.id == Match.team1_id)
        .join(t2, t2.id == Match.team2_id)
        .join(Venue, Venue.id == Match.venue_id, isouter=True)
        .where(*conditions)
        .order_by(*order)
        .limit(limit)
        .offset(offset)
    ).all()
    return rows, total


def match_by_source_id(conn: Connection, source_match_id: str):
    t1, t2 = aliased(Team), aliased(Team)
    return conn.execute(
        select(
            Match.__table__,
            t1.name.label("team1_name"),
            t2.name.label("team2_name"),
            Venue.name.label("venue_label"),
            Venue.city.label("venue_city"),
        )
        .join(t1, t1.id == Match.team1_id)
        .join(t2, t2.id == Match.team2_id)
        .join(Venue, Venue.id == Match.venue_id, isouter=True)
        .where(Match.source_match_id == source_match_id)
    ).one_or_none()


def result_text(m: Any, names: dict[int, str]) -> str:
    """Human-readable result exactly as the source states it."""
    method = f" ({m.outcome_method})" if m.outcome_method else ""
    if m.outcome_winner_id is not None:
        winner = names.get(m.outcome_winner_id, "Unknown team")
        if m.outcome_by_innings and m.outcome_by_runs is not None:
            return f"{winner} won by an innings and {m.outcome_by_runs} runs{method}"
        if m.outcome_by_runs is not None:
            return (
                f"{winner} won by {m.outcome_by_runs} run{'s' * (m.outcome_by_runs != 1)}{method}"
            )
        if m.outcome_by_wickets is not None:
            w = m.outcome_by_wickets
            return f"{winner} won by {w} wicket{'s' * (w != 1)}{method}"
        return f"{winner} won{method}"
    if m.outcome_result == "tie":
        decider = m.outcome_eliminator_id or m.outcome_bowl_out_id
        how = "super over" if m.outcome_eliminator_id else "bowl-out"
        return (
            f"Match tied ({names.get(decider)} won the {how}){method}"
            if decider
            else (f"Match tied{method}")
        )
    if m.outcome_result == "draw":
        return f"Match drawn{method}"
    if m.outcome_result == "no result":
        return f"No result{method}"
    return "Result not recorded"


# --- dataset coverage ----------------------------------------------------------------------------


def dataset_coverage(conn: Connection) -> list[dict]:
    rows = conn.execute(
        select(
            Match.format, func.count(), func.min(Match.start_date), func.max(Match.start_date)
        ).group_by(Match.format)
    ).all()
    order = FORMAT_ORDER
    return sorted(
        (
            {"format": r[0], "matches": r[1], "first_match_date": r[2], "last_match_date": r[3]}
            for r in rows
        ),
        key=lambda r: order.get(r["format"], 9),
    )


def import_target_from(conn: Connection) -> date | None:
    """Earliest start date requested by a completed import of international matches that
    selected matches (``None`` if any such import had no lower bound, or there are none).

    IPL-only imports are ignored: the target describes the international history (the IPL
    began in 2008 and is always imported in full, which says nothing about international
    coverage)."""
    international = [str(f) for f in INTERNATIONAL_FORMATS]
    rows = conn.execute(
        select(ImportRun.date_from).where(
            ImportRun.command == "import",
            ImportRun.status.in_(("succeeded", "completed_with_errors")),
            ImportRun.matches_selected > 0,
            or_(ImportRun.formats.is_(None), ImportRun.formats.overlap(international)),
        )
    ).scalars()
    dates = list(rows)
    if not dates or any(d is None for d in dates):
        return None
    return min(dates)


def players_exist(conn: Connection, ids: list[str]) -> set[str]:
    valid = [i for i in ids if PERSON_ID.fullmatch(i)]
    if not valid:
        return set()
    return set(conn.execute(select(Person.id).where(Person.id.in_(valid))).scalars())
