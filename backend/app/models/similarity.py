"""Derived per-player, per-format counts used by the player-similarity service.

These rows are a rebuildable cache computed by ``python -m app.services.similarity build`` from
the imported deliveries with the statistics engine's own functions. They hold raw counts only;
every rate (average, strike rate, economy, ...) is recomputed from the counts with the engine's
``ratio`` rule, so a rate can never disagree with the rest of the site. Rebuilding replaces a
format's rows in one transaction.
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PlayerFormatFeatures(Base):
    __tablename__ = "player_format_features"
    __table_args__ = (
        CheckConstraint("format IN ('TEST', 'ODI', 'T20I', 'IPL')", name="format_valid"),
        CheckConstraint(
            "matches >= 0 AND bat_innings >= 0 AND bat_balls >= 0 AND bowl_legal_balls >= 0",
            name="counts_non_negative",
        ),
    )

    person_id: Mapped[str] = mapped_column(
        ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    format: Mapped[str] = mapped_column(String(8), primary_key=True)
    matches: Mapped[int] = mapped_column(Integer)  # matches the player was listed in
    first_match_date: Mapped[date | None] = mapped_column(Date)
    last_match_date: Mapped[date | None] = mapped_column(Date)

    bat_innings: Mapped[int] = mapped_column(Integer)
    bat_runs: Mapped[int] = mapped_column(Integer)
    bat_balls: Mapped[int] = mapped_column(Integer)  # balls faced (wides excluded)
    bat_dismissals: Mapped[int] = mapped_column(Integer)
    bat_fours: Mapped[int] = mapped_column(Integer)
    bat_sixes: Mapped[int] = mapped_column(Integer)
    bat_dots: Mapped[int] = mapped_column(Integer)

    bowl_innings: Mapped[int] = mapped_column(Integer)
    bowl_legal_balls: Mapped[int] = mapped_column(Integer)
    bowl_runs: Mapped[int] = mapped_column(Integer)  # runs charged to the bowler
    bowl_wickets: Mapped[int] = mapped_column(Integer)
    bowl_dots: Mapped[int] = mapped_column(Integer)

    catches: Mapped[int] = mapped_column(Integer)
    stumpings: Mapped[int] = mapped_column(Integer)
    run_out_involvements: Mapped[int] = mapped_column(Integer)


class SimilarityBuild(Base):
    """One row per format: when its features were last built and from how many matches."""

    __tablename__ = "similarity_builds"

    format: Mapped[str] = mapped_column(String(8), primary_key=True)
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    matches: Mapped[int] = mapped_column(Integer)
    deliveries: Mapped[int] = mapped_column(Integer)
    players: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[float] = mapped_column(Float)
