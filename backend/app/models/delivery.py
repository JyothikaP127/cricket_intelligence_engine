"""Innings, deliveries and per-delivery events, in source order.

Ordering: ``innings.innings_number`` is the 1-based position in the source ``innings`` array;
``deliveries.sequence`` is the 1-based position within the innings; ``over_number`` is the
source's 0-based over and ``ball_in_over`` the 1-based position within that over (wides and
no-balls included). ``ball_label`` is the source scorecard label (``actual_delivery``).
"""

from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Innings(Base):
    __tablename__ = "innings"
    __table_args__ = (
        UniqueConstraint("match_id", "innings_number", name="uq_innings_match_number"),
        CheckConstraint("innings_number >= 1", name="number_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    innings_number: Mapped[int] = mapped_column(SmallInteger)
    batting_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    # The other team of the match (derived, not a source field).
    bowling_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    # The source only writes these flags when true, so absence is a genuine false.
    is_super_over: Mapped[bool] = mapped_column(Boolean, server_default="false")
    declared: Mapped[bool] = mapped_column(Boolean, server_default="false")
    forfeited: Mapped[bool] = mapped_column(Boolean, server_default="false")
    target_runs: Mapped[int | None] = mapped_column(Integer)
    target_overs: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    penalty_runs_pre: Mapped[int | None] = mapped_column(SmallInteger)
    penalty_runs_post: Mapped[int | None] = mapped_column(SmallInteger)
    # Rare; preserved verbatim (balls appear as both strings and integers in the source).
    miscounted_overs: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class InningsPowerplay(Base):
    __tablename__ = "innings_powerplays"

    innings_id: Mapped[int] = mapped_column(
        ForeignKey("innings.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    # Source over.ball values such as 0.1 and 9.6 (kept as given).
    from_ball: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    to_ball: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    type: Mapped[str] = mapped_column(String(16))


class InningsAbsentHurt(Base):
    __tablename__ = "innings_absent_hurt"

    innings_id: Mapped[int] = mapped_column(
        ForeignKey("innings.id", ondelete="CASCADE"), primary_key=True
    )
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id"), primary_key=True)


class Delivery(Base):
    __tablename__ = "deliveries"
    __table_args__ = (
        UniqueConstraint("innings_id", "sequence", name="uq_deliveries_innings_sequence"),
        UniqueConstraint(
            "innings_id", "over_number", "ball_in_over", name="uq_deliveries_innings_over_ball"
        ),
        CheckConstraint("sequence >= 1 AND over_number >= 0 AND ball_in_over >= 1", name="order"),
        CheckConstraint(
            "runs_batter >= 0 AND runs_extras >= 0 AND runs_total >= 0 AND wides >= 0 "
            "AND noballs >= 0 AND byes >= 0 AND legbyes >= 0 AND penalty >= 0",
            name="runs_non_negative",
        ),
        Index("ix_deliveries_batter_id", "batter_id"),
        Index("ix_deliveries_bowler_id", "bowler_id"),
        Index("ix_deliveries_non_striker_id", "non_striker_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    innings_id: Mapped[int] = mapped_column(ForeignKey("innings.id", ondelete="CASCADE"))
    sequence: Mapped[int] = mapped_column(Integer)
    over_number: Mapped[int] = mapped_column(SmallInteger)
    ball_in_over: Mapped[int] = mapped_column(SmallInteger)
    ball_label: Mapped[str | None] = mapped_column(String(16))

    batter_id: Mapped[str] = mapped_column(ForeignKey("people.id"))
    bowler_id: Mapped[str] = mapped_column(ForeignKey("people.id"))
    non_striker_id: Mapped[str] = mapped_column(ForeignKey("people.id"))

    runs_batter: Mapped[int] = mapped_column(SmallInteger)
    runs_extras: Mapped[int] = mapped_column(SmallInteger)
    runs_total: Mapped[int] = mapped_column(SmallInteger)
    # The source writes non_boundary only when true; NULL = not flagged.
    runs_non_boundary: Mapped[bool | None] = mapped_column(Boolean)

    # Extras breakdown. The source lists only the types that occurred, and their sum is checked
    # against runs_extras during validation, so 0 here is a genuine zero (not missing data).
    wides: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    noballs: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    byes: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    legbyes: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    penalty: Mapped[int] = mapped_column(SmallInteger, server_default="0")


class Wicket(Base):
    __tablename__ = "wickets"
    __table_args__ = (
        UniqueConstraint("delivery_id", "position", name="uq_wickets_delivery_position"),
        Index("ix_wickets_player_out_id", "player_out_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    delivery_id: Mapped[int] = mapped_column(ForeignKey("deliveries.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(SmallInteger)
    # Raw source kind (not constrained: Cricsheet adds kinds, e.g. 'retired not out').
    kind: Mapped[str] = mapped_column(String(32))
    player_out_id: Mapped[str] = mapped_column(ForeignKey("people.id"))


class WicketFielder(Base):
    __tablename__ = "wicket_fielders"
    __table_args__ = (
        CheckConstraint("person_id IS NOT NULL OR is_substitute", name="identified_or_sub"),
        Index("ix_wicket_fielders_person_id", "person_id"),
    )

    wicket_id: Mapped[int] = mapped_column(
        ForeignKey("wickets.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    # NULL only for unnamed substitutes ({"substitute": true} in the source).
    person_id: Mapped[str | None] = mapped_column(ForeignKey("people.id"))
    name: Mapped[str | None] = mapped_column(Text)
    is_substitute: Mapped[bool] = mapped_column(Boolean, server_default="false")


class DeliveryReview(Base):
    """A DRS review on a delivery."""

    __tablename__ = "delivery_reviews"

    delivery_id: Mapped[int] = mapped_column(
        ForeignKey("deliveries.id", ondelete="CASCADE"), primary_key=True
    )
    by_team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    batter_id: Mapped[str | None] = mapped_column(ForeignKey("people.id"))
    batter_name: Mapped[str] = mapped_column(Text)
    umpire_name: Mapped[str | None] = mapped_column(Text)
    decision: Mapped[str] = mapped_column(String(32))  # e.g. "technical failure"
    review_type: Mapped[str | None] = mapped_column(String(16))
    umpires_call: Mapped[bool | None] = mapped_column(Boolean)


class DeliveryReplacement(Base):
    """Player replacements recorded on a delivery (match substitutes or role replacements)."""

    __tablename__ = "delivery_replacements"
    __table_args__ = (
        UniqueConstraint("delivery_id", "kind", "position", name="uq_delivery_replacements"),
        CheckConstraint("kind IN ('match', 'role')", name="kind_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    delivery_id: Mapped[int] = mapped_column(ForeignKey("deliveries.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))
    position: Mapped[int] = mapped_column(SmallInteger)
    in_person_id: Mapped[str | None] = mapped_column(ForeignKey("people.id"))
    in_name: Mapped[str] = mapped_column(Text)
    out_person_id: Mapped[str | None] = mapped_column(ForeignKey("people.id"))
    out_name: Mapped[str | None] = mapped_column(Text)
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    role: Mapped[str | None] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text)
