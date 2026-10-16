"""People (players and officials) keyed by stable Cricsheet registry identifiers."""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

PERSON_ID_PATTERN = "^[0-9a-f]{8}$"


class Person(Base):
    """A person in the Cricsheet register (players and match officials share one register)."""

    __tablename__ = "people"
    __table_args__ = (CheckConstraint(f"id ~ '{PERSON_ID_PATTERN}'", name="id_format"),)

    id: Mapped[str] = mapped_column(String(8), primary_key=True)
    # `name` as used in match data; not unique (two people can share it).
    name: Mapped[str] = mapped_column(Text)
    # Guaranteed-unique display name from people.csv; NULL if the person is not (yet) in the
    # register download (then `in_register` is false and `name` comes from match data).
    unique_name: Mapped[str | None] = mapped_column(Text)
    in_register: Mapped[bool] = mapped_column(Boolean, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    aliases: Mapped[list["PersonAlias"]] = relationship(back_populates="person")
    identifiers: Mapped[list["PersonIdentifier"]] = relationship(back_populates="person")


class PersonAlias(Base):
    """A name a person is known by (register name, unique name, names.csv variant, match name)."""

    __tablename__ = "person_aliases"
    __table_args__ = (Index("ix_person_aliases_alias", "alias"),)

    person_id: Mapped[str] = mapped_column(
        ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    alias: Mapped[str] = mapped_column(Text, primary_key=True)
    # register | names_csv | match
    source: Mapped[str] = mapped_column(String(16))

    person: Mapped[Person] = relationship(back_populates="aliases")


class PersonIdentifier(Base):
    """An external identifier from people.csv ``key_*`` columns (e.g. source='cricinfo')."""

    __tablename__ = "person_identifiers"

    person_id: Mapped[str] = mapped_column(
        ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    external_id: Mapped[str] = mapped_column(Text)

    person: Mapped[Person] = relationship(back_populates="identifiers")
