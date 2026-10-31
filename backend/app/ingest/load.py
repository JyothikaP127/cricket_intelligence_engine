"""Load the register and parsed matches into PostgreSQL.

Idempotency: matches are keyed by ``source_match_id``. A match whose file content (SHA-256) is
unchanged is skipped; a changed match keeps its row ID, and its child rows (players, officials,
awards, innings → deliveries → wickets …) are replaced. Each match is loaded in its own
transaction, so a failing match is rolled back on its own and never corrupts matches that were
already imported.

Both loaders can also run inside a transaction owned by the caller (pass a ``Connection``): each
match then gets a SAVEPOINT, and nothing is committed until the caller commits. The automatic
update uses this to publish new matches only after they have been reconciled.
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Connection, Engine, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.ingest.identity import MatchIdentities, Register
from app.ingest.parse import ParsedMatch
from app.models import (
    Delivery,
    DeliveryReplacement,
    DeliveryReview,
    Innings,
    InningsAbsentHurt,
    InningsPowerplay,
    Match,
    MatchAward,
    MatchOfficial,
    MatchPlayer,
    Person,
    PersonAlias,
    PersonIdentifier,
    Team,
    Venue,
    Wicket,
    WicketFielder,
)

LoadOutcome = Literal["inserted", "updated", "unchanged"]
_BATCH = 2000


@dataclass
class RegisterLoadResult:
    people: int
    aliases: int
    identifiers: int


@contextmanager
def _transaction(bind: Engine | Connection) -> Iterator[Connection]:
    """A new transaction on an engine, or a SAVEPOINT inside the caller's connection."""
    if isinstance(bind, Connection):
        with bind.begin_nested():
            yield bind
    else:
        with bind.begin() as conn:
            yield conn


def _batched(rows: list[dict], size: int = _BATCH) -> Iterable[list[dict]]:
    for start in range(0, len(rows), size):
        yield rows[start : start + size]


def load_register(bind: Engine | Connection, register: Register) -> RegisterLoadResult:
    """Upsert people, aliases and external identifiers from the register (one transaction, or
    a savepoint inside the caller's transaction)."""
    people_rows = [
        {"id": p.identifier, "name": p.name, "unique_name": p.unique_name, "in_register": True}
        for p in register.people.values()
    ]
    alias_rows: dict[tuple[str, str], dict] = {}
    for p in register.people.values():
        for alias in (p.name, p.unique_name):
            alias_rows.setdefault(
                (p.identifier, alias),
                {"person_id": p.identifier, "alias": alias, "source": "register"},
            )
    for identifier, alias in register.variants:
        if identifier in register.people:
            alias_rows.setdefault(
                (identifier, alias),
                {"person_id": identifier, "alias": alias, "source": "names_csv"},
            )
    identifier_rows = [
        {"person_id": p.identifier, "source": source, "external_id": value}
        for p in register.people.values()
        for source, value in p.external_ids.items()
    ]

    with _transaction(bind) as conn:
        for batch in _batched(people_rows):
            stmt = pg_insert(Person).values(batch)
            conn.execute(
                stmt.on_conflict_do_update(
                    index_elements=[Person.id],
                    set_={
                        "name": stmt.excluded.name,
                        "unique_name": stmt.excluded.unique_name,
                        "in_register": True,
                        "updated_at": func.now(),
                    },
                    where=(Person.name != stmt.excluded.name)
                    | (Person.unique_name.is_distinct_from(stmt.excluded.unique_name))
                    | (Person.in_register.is_(False)),
                )
            )
        for batch in _batched(list(alias_rows.values())):
            conn.execute(pg_insert(PersonAlias).values(batch).on_conflict_do_nothing())
        for batch in _batched(identifier_rows):
            stmt = pg_insert(PersonIdentifier).values(batch)
            conn.execute(
                stmt.on_conflict_do_update(
                    index_elements=[PersonIdentifier.person_id, PersonIdentifier.source],
                    set_={"external_id": stmt.excluded.external_id},
                )
            )
    return RegisterLoadResult(len(people_rows), len(alias_rows), len(identifier_rows))


class MatchLoader:
    def __init__(self, bind: Engine | Connection, import_run_id: int | None) -> None:
        self.bind = bind
        self.import_run_id = import_run_id
        self._teams: dict[str, int] = {}
        self._venues: dict[tuple[str, str | None], int] = {}

    # --- lookups ---------------------------------------------------------------------------

    def _team_id(self, conn: Connection, name: str) -> int:
        if name not in self._teams:
            conn.execute(pg_insert(Team).values(name=name).on_conflict_do_nothing())
            self._teams[name] = conn.execute(select(Team.id).where(Team.name == name)).scalar_one()
        return self._teams[name]

    def _venue_id(self, conn: Connection, match: ParsedMatch) -> int | None:
        if match.venue is None:
            return None
        key = (match.venue, match.city)
        if key not in self._venues:
            conn.execute(
                pg_insert(Venue)
                .values(name=match.venue, city=match.city, cricsheet_id=match.venue_registry_id)
                .on_conflict_do_nothing(constraint="uq_venues_name_city")
            )
            condition = Venue.city.is_(None) if match.city is None else Venue.city == match.city
            self._venues[key] = conn.execute(
                select(Venue.id).where(Venue.name == match.venue, condition)
            ).scalar_one()
        venue_id = self._venues[key]
        if match.venue_registry_id:
            conn.execute(
                update(Venue)
                .where(Venue.id == venue_id, Venue.cricsheet_id.is_(None))
                .values(cricsheet_id=match.venue_registry_id)
            )
        return venue_id

    def _ensure_people(self, conn: Connection, match: ParsedMatch) -> None:
        """Create people missing from the register download (flagged in_register=false) and
        record every match name as an alias of its registry ID."""
        rows = [
            {"id": pid, "name": name, "unique_name": None, "in_register": False}
            for name, pid in match.registry.items()
        ]
        if rows:
            conn.execute(pg_insert(Person).values(rows).on_conflict_do_nothing())
            conn.execute(
                pg_insert(PersonAlias)
                .values(
                    [
                        {"person_id": pid, "alias": name, "source": "match"}
                        for name, pid in match.registry.items()
                    ]
                )
                .on_conflict_do_nothing()
            )

    # --- loading ---------------------------------------------------------------------------

    def load(self, match: ParsedMatch, *, force: bool = False) -> LoadOutcome:
        """Insert or update one match in its own transaction (rolled back on any error)."""
        try:
            return self._load(match, force=force)
        except Exception:
            # Cached team/venue IDs may refer to rows created in the rolled-back transaction.
            self._teams.clear()
            self._venues.clear()
            raise

    def _load(self, match: ParsedMatch, *, force: bool) -> LoadOutcome:
        with _transaction(self.bind) as conn:
            existing = conn.execute(
                select(Match.id, Match.content_sha256).where(
                    Match.source_match_id == match.source_match_id
                )
            ).one_or_none()
            if (
                existing is not None
                and existing.content_sha256 == match.content_sha256
                and not force
            ):
                return "unchanged"

            self._ensure_people(conn, match)
            values = self._match_values(conn, match)
            if existing is None:
                match_id = conn.execute(
                    insert(Match).values(values).returning(Match.id)
                ).scalar_one()
                outcome: LoadOutcome = "inserted"
            else:
                match_id = existing.id
                conn.execute(
                    update(Match)
                    .where(Match.id == match_id)
                    .values(**values, updated_at=func.now())
                )
                for table in (Innings, MatchPlayer, MatchOfficial, MatchAward):
                    conn.execute(delete(table).where(table.match_id == match_id))
                outcome = "updated"
            self._load_children(conn, match_id, match)
        return outcome

    def _match_values(self, conn: Connection, m: ParsedMatch) -> dict:
        team = lambda name: None if name is None else self._team_id(conn, name)  # noqa: E731
        return {
            "source_match_id": m.source_match_id,
            "format": str(m.format),
            "match_type": m.match_type,
            "gender": m.gender,
            "team_type": m.team_type,
            "match_type_number": m.match_type_number,
            "start_date": m.start_date,
            "end_date": m.end_date,
            "dates": m.dates,
            "season": m.season,
            "event_name": m.event_name,
            "event_sub_name": m.event_sub_name,
            "event_match_number": m.event_match_number,
            "event_group": m.event_group,
            "event_stage": m.event_stage,
            "venue_id": self._venue_id(conn, m),
            "venue_name": m.venue,
            "city": m.city,
            "team1_id": team(m.teams[0]),
            "team2_id": team(m.teams[1]),
            "balls_per_over": m.balls_per_over,
            "overs_limit": m.overs_limit,
            "toss_winner_id": team(m.toss_winner),
            "toss_decision": m.toss_decision,
            "toss_uncontested": m.toss_uncontested,
            "outcome_winner_id": team(m.outcome_winner),
            "outcome_result": m.outcome_result,
            "outcome_by_runs": m.outcome_by_runs,
            "outcome_by_wickets": m.outcome_by_wickets,
            "outcome_by_innings": m.outcome_by_innings,
            "outcome_method": m.outcome_method,
            "outcome_eliminator_id": team(m.outcome_eliminator),
            "outcome_bowl_out_id": team(m.outcome_bowl_out),
            "source_missing": m.source_missing,
            "source_extra": m.source_extra,
            "data_version": m.data_version,
            "source_created": m.source_created,
            "source_revision": m.source_revision,
            "source_archive": m.source_archive,
            "content_sha256": m.content_sha256,
            "last_import_run_id": self.import_run_id,
        }

    def _load_children(self, conn: Connection, match_id: int, m: ParsedMatch) -> None:
        ids = MatchIdentities(m.registry)
        team = lambda name: self._team_id(conn, name)  # noqa: E731

        players = [
            {
                "match_id": match_id,
                "person_id": ids.resolve(name, "player"),
                "team_id": team(team_name),
                "squad_position": pos,
            }
            for team_name, names in m.players.items()
            for pos, name in enumerate(names, start=1)
        ]
        if players:
            conn.execute(insert(MatchPlayer), players)
        officials = [
            {
                "match_id": match_id,
                "role": role,
                "position": pos,
                "person_id": ids.resolve_optional(name),
                "name": name,
            }
            for role, names in m.officials.items()
            for pos, name in enumerate(names, start=1)
        ]
        if officials:
            conn.execute(insert(MatchOfficial), officials)
        awards = [
            {
                "match_id": match_id,
                "award": "player_of_match",
                "position": pos,
                "person_id": ids.resolve_optional(name),
                "name": name,
            }
            for pos, name in enumerate(m.player_of_match, start=1)
        ]
        if awards:
            conn.execute(insert(MatchAward), awards)

        for inn in m.innings:
            bowling_team = m.teams[1] if inn.team == m.teams[0] else m.teams[0]
            innings_id = conn.execute(
                insert(Innings)
                .values(
                    match_id=match_id,
                    innings_number=inn.number,
                    batting_team_id=team(inn.team),
                    bowling_team_id=team(bowling_team),
                    is_super_over=inn.is_super_over,
                    declared=inn.declared,
                    forfeited=inn.forfeited,
                    target_runs=inn.target_runs,
                    target_overs=inn.target_overs,
                    penalty_runs_pre=inn.penalty_runs_pre,
                    penalty_runs_post=inn.penalty_runs_post,
                    miscounted_overs=inn.miscounted_overs,
                )
                .returning(Innings.id)
            ).scalar_one()
            if inn.powerplays:
                conn.execute(
                    insert(InningsPowerplay),
                    [
                        {
                            "innings_id": innings_id,
                            "position": pos,
                            "from_ball": pp.from_ball,
                            "to_ball": pp.to_ball,
                            "type": pp.type,
                        }
                        for pos, pp in enumerate(inn.powerplays, start=1)
                    ],
                )
            if inn.absent_hurt:
                conn.execute(
                    insert(InningsAbsentHurt),
                    [
                        {"innings_id": innings_id, "person_id": ids.resolve(name, "absent_hurt")}
                        for name in dict.fromkeys(inn.absent_hurt)
                    ],
                )
            if inn.deliveries:
                self._load_deliveries(conn, innings_id, inn.deliveries, ids, team, m)

    def _load_deliveries(self, conn, innings_id, deliveries, ids, team, m) -> None:
        rows = [
            {
                "innings_id": innings_id,
                "sequence": d.sequence,
                "over_number": d.over_number,
                "ball_in_over": d.ball_in_over,
                "ball_label": d.ball_label,
                "batter_id": ids.resolve(d.batter, "batter"),
                "bowler_id": ids.resolve(d.bowler, "bowler"),
                "non_striker_id": ids.resolve(d.non_striker, "non_striker"),
                "runs_batter": d.runs_batter,
                "runs_extras": d.runs_extras,
                "runs_total": d.runs_total,
                "runs_non_boundary": d.non_boundary,
                "wides": d.extras.get("wides", 0),
                "noballs": d.extras.get("noballs", 0),
                "byes": d.extras.get("byes", 0),
                "legbyes": d.extras.get("legbyes", 0),
                "penalty": d.extras.get("penalty", 0),
            }
            for d in deliveries
        ]
        delivery_ids = (
            conn.execute(
                insert(Delivery).returning(Delivery.id, sort_by_parameter_order=True), rows
            )
            .scalars()
            .all()
        )

        wicket_rows, wicket_fielders, reviews, replacements = [], [], [], []
        for delivery_id, d in zip(delivery_ids, deliveries, strict=True):
            for pos, w in enumerate(d.wickets, start=1):
                wicket_rows.append(
                    {
                        "delivery_id": delivery_id,
                        "position": pos,
                        "kind": w.kind,
                        "player_out_id": ids.resolve(w.player_out, "player_out"),
                    }
                )
                wicket_fielders.append(w.fielders)
            if d.review is not None:
                r = d.review
                reviews.append(
                    {
                        "delivery_id": delivery_id,
                        "by_team_id": None if r.by is None else team(r.by),
                        "batter_id": ids.resolve_optional(r.batter),
                        "batter_name": r.batter,
                        "umpire_name": r.umpire,
                        "decision": r.decision,
                        "review_type": r.review_type,
                        "umpires_call": r.umpires_call,
                    }
                )
            for pos, rep in enumerate(d.replacements, start=1):
                replacements.append(
                    {
                        "delivery_id": delivery_id,
                        "kind": rep.kind,
                        "position": pos,
                        "in_person_id": ids.resolve_optional(rep.in_name),
                        "in_name": rep.in_name,
                        "out_person_id": ids.resolve_optional(rep.out_name),
                        "out_name": rep.out_name,
                        "team_id": None if rep.team is None else team(rep.team),
                        "role": rep.role,
                        "reason": rep.reason,
                    }
                )

        if wicket_rows:
            wicket_ids = (
                conn.execute(
                    insert(Wicket).returning(Wicket.id, sort_by_parameter_order=True), wicket_rows
                )
                .scalars()
                .all()
            )
            fielder_rows = [
                {
                    "wicket_id": wicket_id,
                    "position": pos,
                    "person_id": ids.resolve_optional(f.name) if f.name else None,
                    "name": f.name,
                    "is_substitute": f.substitute,
                }
                for wicket_id, fielders in zip(wicket_ids, wicket_fielders, strict=True)
                for pos, f in enumerate(fielders, start=1)
            ]
            if fielder_rows:
                conn.execute(insert(WicketFielder), fielder_rows)
        if reviews:
            conn.execute(insert(DeliveryReview), reviews)
        if replacements:
            conn.execute(insert(DeliveryReplacement), replacements)
