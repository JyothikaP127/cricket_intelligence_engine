"""Matches, teams, venues and per-match participants.

Optional source fields map to nullable columns: NULL always means "not supplied by the source",
never zero or false.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

MATCH_FORMATS = ("TEST", "ODI", "T20I", "IPL")


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)


class Venue(Base):
    """A venue as named in the source (name + city). Cricsheet venue IDs exist only in
    data_version >= 1.3.0 files, so they are optional."""

    __tablename__ = "venues"
    __table_args__ = (
        UniqueConstraint(
            "name", "city", name="uq_venues_name_city", postgresql_nulls_not_distinct=True
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    cricsheet_id: Mapped[str | None] = mapped_column(String(8))


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (
        CheckConstraint(f"format IN {MATCH_FORMATS}", name="format_valid"),
        CheckConstraint("end_date >= start_date", name="dates_ordered"),
        CheckConstraint("team1_id <> team2_id", name="distinct_teams"),
        CheckConstraint("toss_decision IN ('bat', 'field')", name="toss_decision_valid"),
        Index("ix_matches_format_start_date", "format", "start_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), server_default="cricsheet")
    # Cricsheet match ID (archive member name without ".json").
    source_match_id: Mapped[str] = mapped_column(String(32), unique=True)
    format: Mapped[str] = mapped_column(String(8))
    match_type: Mapped[str] = mapped_column(String(16))  # raw info.match_type
    gender: Mapped[str] = mapped_column(String(16))
    team_type: Mapped[str] = mapped_column(String(16))
    match_type_number: Mapped[int | None] = mapped_column(Integer)

    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    dates: Mapped[list[date]] = mapped_column(ARRAY(Date))
    season: Mapped[str] = mapped_column(String(16))

    event_name: Mapped[str | None] = mapped_column(Text)
    event_sub_name: Mapped[str | None] = mapped_column(Text)
    event_match_number: Mapped[int | None] = mapped_column(Integer)
    event_group: Mapped[str | None] = mapped_column(Text)
    event_stage: Mapped[str | None] = mapped_column(Text)

    venue_id: Mapped[int | None] = mapped_column(ForeignKey("venues.id"))
    venue_name: Mapped[str | None] = mapped_column(Text)  # as written in this match
    city: Mapped[str | None] = mapped_column(Text)

    team1_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    team2_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    balls_per_over: Mapped[int] = mapped_column(SmallInteger)
    overs_limit: Mapped[int | None] = mapped_column(SmallInteger)  # absent for Tests

    toss_winner_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    toss_decision: Mapped[str | None] = mapped_column(String(8))
    toss_uncontested: Mapped[bool | None] = mapped_column(Boolean)

    # Outcome, exactly as supplied. A decided match has a winner; otherwise `result` is
    # 'draw' | 'tie' | 'no result'. Margins are NULL when not given.
    outcome_winner_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    outcome_result: Mapped[str | None] = mapped_column(String(16))
    outcome_by_runs: Mapped[int | None] = mapped_column(Integer)
    outcome_by_wickets: Mapped[int | None] = mapped_column(SmallInteger)
    outcome_by_innings: Mapped[bool | None] = mapped_column(Boolean)
    outcome_method: Mapped[str | None] = mapped_column(Text)
    outcome_eliminator_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    outcome_bowl_out_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))

    # Rare source fields preserved verbatim: info.missing, info.supersubs, info.bowl_out.
    source_missing: Mapped[list[Any] | None] = mapped_column(JSONB)
    source_extra: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    # Provenance
    data_version: Mapped[str] = mapped_column(String(16))
    source_created: Mapped[date | None] = mapped_column(Date)
    source_revision: Mapped[int | None] = mapped_column(Integer)
    source_archive: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str] = mapped_column(String(64))
    last_import_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_runs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MatchPlayer(Base):
    """A person listed in ``info.players`` for a team (squad order preserved)."""

    __tablename__ = "match_players"
    __table_args__ = (Index("ix_match_players_person_id", "person_id"),)

    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True
    )
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id"), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    squad_position: Mapped[int] = mapped_column(SmallInteger)


class MatchOfficial(Base):
    __tablename__ = "match_officials"
    __table_args__ = (
        CheckConstraint(
            "role IN ('umpire', 'tv_umpire', 'reserve_umpire', 'match_referee')",
            name="role_valid",
        ),
    )

    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(16), primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    person_id: Mapped[str | None] = mapped_column(ForeignKey("people.id"))
    name: Mapped[str] = mapped_column(Text)


class MatchAward(Base):
    """Player-of-the-match awards (``info.player_of_match``), in source order."""

    __tablename__ = "match_awards"

    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True
    )
    award: Mapped[str] = mapped_column(String(32), primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    person_id: Mapped[str | None] = mapped_column(ForeignKey("people.id"))
    name: Mapped[str] = mapped_column(Text)
