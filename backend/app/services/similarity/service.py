"""Read the stored per-format counts and run the similarity model for one player."""

from dataclasses import dataclass, replace
from datetime import datetime

from sqlalchemy import Connection, func, select

from app.ingest.sources import MatchFormat
from app.models import Match, Person, PlayerFormatFeatures, SimilarityBuild
from app.services.similarity.model import (
    MINIMUMS,
    Counts,
    Minimums,
    Profile,
    SimilarityOutcome,
    default_profile,
    eligible_profiles,
    find_similar,
)
from app.services.stats import PlayerNotFound
from app.services.stats import repository as repo

COUNT_FIELDS = (
    "matches",
    "bat_innings",
    "bat_runs",
    "bat_balls",
    "bat_dismissals",
    "bat_fours",
    "bat_sixes",
    "bat_dots",
    "bowl_innings",
    "bowl_legal_balls",
    "bowl_runs",
    "bowl_wickets",
    "bowl_dots",
    "catches",
    "stumpings",
    "run_out_involvements",
)


class SimilarityNotBuilt(LookupError):
    """Features for this format have not been built yet."""


@dataclass
class BuildInfo:
    built_at: datetime
    matches_at_build: int
    matches_now: int

    @property
    def stale(self) -> bool:
        return self.matches_at_build != self.matches_now


@dataclass
class SimilarityResult:
    player_id: str
    name: str
    format: str
    counts: Counts
    minimums: Minimums
    available_profiles: list[Profile]
    outcome: SimilarityOutcome
    build: BuildInfo


def minimums_for(fmt: str, min_innings: int | None) -> Minimums:
    base = MINIMUMS[fmt]
    if min_innings is None or min_innings <= base.innings:
        return base
    return replace(base, innings=min_innings)


class SimilarityService:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def build_info(self, fmt: str) -> BuildInfo:
        build = self.conn.execute(
            select(SimilarityBuild.built_at, SimilarityBuild.matches).where(
                SimilarityBuild.format == fmt
            )
        ).one_or_none()
        if build is None:
            raise SimilarityNotBuilt(fmt)
        now = self.conn.execute(
            select(func.count()).select_from(Match).where(Match.format == fmt)
        ).scalar_one()
        return BuildInfo(build.built_at, build.matches, now)

    def population(self, fmt: str) -> list[Counts]:
        columns = [getattr(PlayerFormatFeatures, f) for f in COUNT_FIELDS]
        rows = self.conn.execute(
            select(
                PlayerFormatFeatures.person_id,
                func.coalesce(Person.unique_name, Person.name),
                *columns,
            )
            .join(Person, Person.id == PlayerFormatFeatures.person_id)
            .where(PlayerFormatFeatures.format == fmt)
            .order_by(PlayerFormatFeatures.person_id)
        )
        return [Counts(r[0], r[1], *r[2:]) for r in rows]

    def similar(
        self,
        player_id: str,
        fmt: MatchFormat | str,
        *,
        profile: Profile | None = None,
        limit: int = 10,
        min_innings: int | None = None,
    ) -> SimilarityResult:
        fmt = str(fmt)
        person = repo.get_person(self.conn, player_id)
        if person is None:
            raise PlayerNotFound(player_id)
        build = self.build_info(fmt)
        population = self.population(fmt)
        name = person.unique_name or person.name
        target = next((c for c in population if c.person_id == player_id), Counts(player_id, name))
        minimums = minimums_for(fmt, min_innings)
        chosen = profile or default_profile(target, minimums)
        outcome = find_similar(target, population, chosen, minimums, limit)
        return SimilarityResult(
            player_id=player_id,
            name=name,
            format=fmt,
            counts=target,
            minimums=minimums,
            available_profiles=eligible_profiles(target, minimums),
            outcome=outcome,
            build=build,
        )
