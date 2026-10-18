"""Database access for the statistics engine (SQLAlchemy Core, read-only).

Every function issues a fixed number of queries (no N+1) and loads only the deliveries a
calculation needs: for a player, the deliveries they faced or were at the crease for, were
dismissed on, fielded on, and every ball of each over they bowled (needed for maidens). Those
rows are found through indexes on batter, non-striker, bowler, wicket and fielder IDs.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import (
    CTE,
    BigInteger,
    Connection,
    Select,
    and_,
    any_,
    bindparam,
    or_,
    select,
    union,
)
from sqlalchemy.dialects.postgresql import ARRAY

from app.ingest.sources import INTERNATIONAL_FORMATS, MatchFormat
from app.models import (
    Delivery,
    Innings,
    Match,
    MatchPlayer,
    Person,
    Wicket,
    WicketFielder,
)
from app.services.stats.models import Appearance, Ball, Fielder, InningsInfo, WicketEvent


@dataclass(frozen=True)
class StatsFilter:
    """Which matches a statistic covers. A single format is required unless
    ``combine_formats`` is set explicitly; then the three international formats (Test, ODI,
    T20I) are aggregated. IPL is only ever included when it is the selected format.

    ``team_id`` keeps only matches in which ``player_id`` played for that team (e.g. one IPL
    franchise); both must be given together."""

    format: MatchFormat | None = None
    date_from: date | None = None  # match start date, inclusive
    date_to: date | None = None
    opponent_id: int | None = None
    venue_id: int | None = None
    innings_number: int | None = None
    combine_formats: bool = False
    team_id: int | None = None
    player_id: str | None = None

    def __post_init__(self) -> None:
        if (self.team_id is None) != (self.player_id is None):
            raise ValueError("team_id and player_id must be given together")
        if self.format is None and not self.combine_formats:
            raise ValueError("a format is required (or set combine_formats=True explicitly)")
        if self.format is not None and self.combine_formats:
            raise ValueError("choose either one format or combine_formats, not both")
        if self.date_from and self.date_to and self.date_to < self.date_from:
            raise ValueError("date_to is earlier than date_from")

    @property
    def formats(self) -> list[str]:
        if self.combine_formats:
            return [str(f) for f in INTERNATIONAL_FORMATS]
        return [str(self.format)]

    def describe(self) -> dict:
        return {
            "formats": self.formats,
            "combined": self.combine_formats,
            "date_from": self.date_from,
            "date_to": self.date_to,
            "opponent_id": self.opponent_id,
            "venue_id": self.venue_id,
            "innings_number": self.innings_number,
            "team_id": self.team_id,
        }


def _match_conditions(flt: StatsFilter) -> list:
    conditions = [Match.format.in_(flt.formats)]
    if flt.date_from is not None:
        conditions.append(Match.start_date >= flt.date_from)
    if flt.date_to is not None:
        conditions.append(Match.start_date <= flt.date_to)
    if flt.venue_id is not None:
        conditions.append(Match.venue_id == flt.venue_id)
    if flt.opponent_id is not None:
        conditions.append(or_(Match.team1_id == flt.opponent_id, Match.team2_id == flt.opponent_id))
    if flt.team_id is not None:
        conditions.append(
            Match.id.in_(
                select(MatchPlayer.match_id).where(
                    MatchPlayer.person_id == flt.player_id, MatchPlayer.team_id == flt.team_id
                )
            )
        )
    return conditions


def _innings_scope(flt: StatsFilter) -> Select:
    stmt = (
        select(Innings.id).join(Match, Match.id == Innings.match_id).where(*_match_conditions(flt))
    )
    if flt.innings_number is not None:
        stmt = stmt.where(Innings.innings_number == flt.innings_number)
    return stmt


# --- people / appearances ---------------------------------------------------------------------


def get_person(conn: Connection, person_id: str):
    return conn.execute(
        select(Person.id, Person.name, Person.unique_name).where(Person.id == person_id)
    ).one_or_none()


def names_for(conn: Connection, person_ids: Iterable[str]) -> dict[str, str]:
    ids = sorted({p for p in person_ids if p})
    if not ids:
        return {}
    rows = conn.execute(
        select(Person.id, Person.unique_name, Person.name).where(
            Person.id == any_(bindparam("ids", ids, type_=ARRAY(Person.id.type)))
        )
    )
    return {r.id: r.unique_name or r.name for r in rows}


def appearances(conn: Connection, person_id: str, flt: StatsFilter) -> list[Appearance]:
    """Matches the player was listed in, oldest first."""
    rows = conn.execute(
        select(
            Match.id,
            Match.format,
            Match.start_date,
            MatchPlayer.team_id,
            Match.team1_id,
            Match.team2_id,
            Match.venue_id,
            Match.outcome_winner_id,
            Match.outcome_result,
            Match.outcome_eliminator_id,
            Match.outcome_bowl_out_id,
        )
        .join(MatchPlayer, MatchPlayer.match_id == Match.id)
        .where(MatchPlayer.person_id == person_id, *_match_conditions(flt))
        .order_by(Match.start_date, Match.id)
    )
    result = []
    for r in rows:
        opponent = r.team2_id if r.team_id == r.team1_id else r.team1_id
        if flt.opponent_id is not None and opponent != flt.opponent_id:
            continue  # the player's own team was the filter team (e.g. switched countries)
        result.append(
            Appearance(
                r.id,
                r.format,
                r.start_date,
                r.team_id,
                opponent,
                r.venue_id,
                r.outcome_winner_id,
                r.outcome_result,
                r.outcome_eliminator_id,
                r.outcome_bowl_out_id,
            )
        )
    return result


# --- deliveries -----------------------------------------------------------------------------------


def _load_balls(conn: Connection, delivery_ids_stmt: Select) -> list[Ball]:
    """Materialise deliveries (with wickets and fielders) selected by ``delivery_ids_stmt``.

    Four queries: deliveries, their innings/matches, wickets, fielders. Rows are unpacked
    positionally: attribute access on SQLAlchemy rows is ~100x slower and dominated the cost
    for large result sets.
    """
    deliveries = conn.execute(
        select(
            Delivery.id,
            Delivery.innings_id,
            Delivery.sequence,
            Delivery.over_number,
            Delivery.batter_id,
            Delivery.bowler_id,
            Delivery.non_striker_id,
            Delivery.runs_batter,
            Delivery.runs_extras,
            Delivery.runs_total,
            Delivery.wides,
            Delivery.noballs,
            Delivery.byes,
            Delivery.legbyes,
            Delivery.penalty,
            Delivery.runs_non_boundary,
        ).where(Delivery.id.in_(delivery_ids_stmt.scalar_subquery()))
    ).all()
    if not deliveries:
        return []
    infos = _innings_infos(conn, {row[1] for row in deliveries})

    id_array = bindparam("ids", [row[0] for row in deliveries], type_=ARRAY(BigInteger))
    wicket_rows = conn.execute(
        select(Wicket.id, Wicket.delivery_id, Wicket.kind, Wicket.player_out_id)
        .where(Wicket.delivery_id == any_(id_array))
        .order_by(Wicket.delivery_id, Wicket.position)
    ).all()
    fielders: dict[int, list[Fielder]] = defaultdict(list)
    if wicket_rows:
        wicket_ids = bindparam("wids", [w[0] for w in wicket_rows], type_=ARRAY(BigInteger))
        for wicket_id, person_id, is_substitute in conn.execute(
            select(WicketFielder.wicket_id, WicketFielder.person_id, WicketFielder.is_substitute)
            .where(WicketFielder.wicket_id == any_(wicket_ids))
            .order_by(WicketFielder.wicket_id, WicketFielder.position)
        ):
            fielders[wicket_id].append(Fielder(person_id, is_substitute))
    wickets: dict[int, list[WicketEvent]] = defaultdict(list)
    for wicket_id, delivery_id, kind, player_out_id in wicket_rows:
        wickets[delivery_id].append(WicketEvent(kind, player_out_id, tuple(fielders[wicket_id])))

    no_wickets: tuple[WicketEvent, ...] = ()
    return [
        Ball(
            infos[innings_id],
            sequence,
            over_number,
            batter,
            bowler,
            non_striker,
            runs_batter,
            runs_extras,
            runs_total,
            wides,
            noballs,
            byes,
            legbyes,
            penalty,
            non_boundary,
            tuple(wickets[did]) if did in wickets else no_wickets,
        )
        for (
            did,
            innings_id,
            sequence,
            over_number,
            batter,
            bowler,
            non_striker,
            runs_batter,
            runs_extras,
            runs_total,
            wides,
            noballs,
            byes,
            legbyes,
            penalty,
            non_boundary,
        ) in deliveries
    ]


def _innings_infos(conn: Connection, innings_ids: Iterable[int]) -> dict[int, InningsInfo]:
    ids = bindparam("iids", sorted(innings_ids), type_=ARRAY(BigInteger))
    rows = conn.execute(
        select(
            Innings.id,
            Innings.match_id,
            Match.format,
            Match.start_date,
            Innings.innings_number,
            Innings.batting_team_id,
            Innings.bowling_team_id,
            Match.venue_id,
            Innings.is_super_over,
            Match.balls_per_over,
            Innings.miscounted_overs,
            Innings.penalty_runs_pre,
            Innings.penalty_runs_post,
            Innings.declared,
            Innings.forfeited,
            Innings.target_runs,
            Innings.target_overs,
        )
        .join(Match, Match.id == Innings.match_id)
        .where(Innings.id == any_(ids))
    )
    return {
        r.id: InningsInfo(
            innings_id=r.id,
            match_id=r.match_id,
            format=r.format,
            start_date=r.start_date,
            innings_number=r.innings_number,
            batting_team_id=r.batting_team_id,
            bowling_team_id=r.bowling_team_id,
            venue_id=r.venue_id,
            is_super_over=r.is_super_over,
            balls_per_over=r.balls_per_over,
            miscounted_overs=frozenset(int(k) for k in (r.miscounted_overs or {})),
            penalty_runs_pre=r.penalty_runs_pre,
            penalty_runs_post=r.penalty_runs_post,
            declared=r.declared,
            forfeited=r.forfeited,
            target_runs=r.target_runs,
            target_overs=r.target_overs,
        )
        for r in rows
    }


def player_balls(
    conn: Connection, person_id: str, flt: StatsFilter, match_ids: Sequence[int] | None = None
) -> list[Ball]:
    """Every delivery needed for the player's batting, bowling and fielding within ``flt``
    (optionally only in ``match_ids``, e.g. one page of match history)."""
    scope_stmt = _innings_scope(flt)
    if match_ids is not None:
        scope_stmt = scope_stmt.where(
            Innings.match_id
            == any_(bindparam("scope_mids", list(match_ids), type_=ARRAY(BigInteger)))
        )
    scope = scope_stmt.scalar_subquery()

    def player_rows(*columns, condition) -> CTE:
        # MATERIALIZED makes PostgreSQL find the player's rows through the per-player index first
        # and apply the format/date scope afterwards. Otherwise, for long careers, it scans every
        # delivery of every innings in scope (about 30k pages for a 160-Test player) because the
        # player's share of each innings is underestimated. The selected rows are identical.
        return select(*columns).where(condition).distinct().cte().prefix_with("MATERIALIZED")

    batted = player_rows(
        Delivery.id, Delivery.innings_id, condition=Delivery.batter_id == person_id
    )
    at_other_end = player_rows(
        Delivery.id, Delivery.innings_id, condition=Delivery.non_striker_id == person_id
    )
    overs = player_rows(
        Delivery.innings_id, Delivery.over_number, condition=Delivery.bowler_id == person_id
    )
    in_scope = Delivery.innings_id.in_(scope)
    ids = union(
        select(batted.c.id).where(batted.c.innings_id.in_(scope)),
        select(at_other_end.c.id).where(at_other_end.c.innings_id.in_(scope)),
        select(Wicket.delivery_id)
        .join(Delivery, Delivery.id == Wicket.delivery_id)
        .where(Wicket.player_out_id == person_id, in_scope),
        # Whole overs the player bowled (other bowlers' balls in a shared over matter for
        # maidens; they are not credited to this player).
        select(Delivery.id).join(
            overs,
            and_(
                overs.c.innings_id == Delivery.innings_id,
                overs.c.over_number == Delivery.over_number,
                overs.c.innings_id.in_(scope),
            ),
        ),
        select(Wicket.delivery_id)
        .join(WicketFielder, WicketFielder.wicket_id == Wicket.id)
        .join(Delivery, Delivery.id == Wicket.delivery_id)
        .where(WicketFielder.person_id == person_id, in_scope),
    )
    return _load_balls(conn, select(ids.subquery().c[0]))


def matchup_balls(conn: Connection, batter_id: str, bowler_id: str, flt: StatsFilter) -> list[Ball]:
    scope = _innings_scope(flt).scalar_subquery()
    return _load_balls(
        conn,
        select(Delivery.id).where(
            Delivery.batter_id == batter_id,
            Delivery.bowler_id == bowler_id,
            Delivery.innings_id.in_(scope),
        ),
    )


def match_balls(conn: Connection, match_ids: Sequence[int]) -> list[Ball]:
    ids = bindparam("mids", list(match_ids), type_=ARRAY(BigInteger))
    return _load_balls(
        conn,
        select(Delivery.id)
        .join(Innings, Innings.id == Delivery.innings_id)
        .where(Innings.match_id == any_(ids)),
    )


def match_innings(conn: Connection, match_ids: Sequence[int]) -> dict[int, list[InningsInfo]]:
    """All innings of the matches, including any without deliveries (e.g. forfeited)."""
    ids = bindparam("mids", list(match_ids), type_=ARRAY(BigInteger))
    innings_ids = conn.execute(select(Innings.id).where(Innings.match_id == any_(ids))).scalars()
    by_match: dict[int, list[InningsInfo]] = defaultdict(list)
    for info in _innings_infos(conn, list(innings_ids)).values():
        by_match[info.match_id].append(info)
    for infos in by_match.values():
        infos.sort(key=lambda i: i.innings_number)
    return by_match


def match_squads(conn: Connection, match_ids: Sequence[int]) -> dict[tuple[int, int], list[str]]:
    ids = bindparam("mids", list(match_ids), type_=ARRAY(BigInteger))
    squads: dict[tuple[int, int], list[str]] = defaultdict(list)
    for r in conn.execute(
        select(MatchPlayer.match_id, MatchPlayer.team_id, MatchPlayer.person_id)
        .where(MatchPlayer.match_id == any_(ids))
        .order_by(MatchPlayer.match_id, MatchPlayer.team_id, MatchPlayer.squad_position)
    ):
        squads[(r.match_id, r.team_id)].append(r.person_id)
    return squads


def source_match_ids(conn: Connection, match_ids: Sequence[int]) -> dict[int, str]:
    if not match_ids:
        return {}
    ids = bindparam("mids", list(match_ids), type_=ARRAY(BigInteger))
    return dict(
        conn.execute(select(Match.id, Match.source_match_id).where(Match.id == any_(ids))).all()
    )
