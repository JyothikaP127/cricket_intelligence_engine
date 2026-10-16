"""Player identity: the Cricsheet register (people.csv / names.csv) and per-match name mapping.

Primary identity is the 8-character Cricsheet identifier. Within a match, names are mapped with
that match's own ``info.registry.people`` table, which Cricsheet guarantees is correct for the
match. The global register is used for display names, aliases and external identifiers, and to
suggest candidates when a name cannot be mapped (suggestions are reported, never applied).
"""

import csv
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

PERSON_ID = re.compile(r"[0-9a-f]{8}")
KEY_PREFIX = "key_"


@dataclass
class RegisterPerson:
    identifier: str
    name: str
    unique_name: str
    external_ids: dict[str, str] = field(default_factory=dict)


@dataclass
class Register:
    people: dict[str, RegisterPerson]
    variants: list[tuple[str, str]]  # (identifier, alias) from names.csv
    invalid_rows: list[str] = field(default_factory=list)

    def candidates_for(self, name: str) -> list[str]:
        """Register identifiers whose name, unique name or variant equals ``name``."""
        return sorted(self._index().get(name, set()))

    def _index(self) -> dict[str, set[str]]:
        if not hasattr(self, "_name_index"):
            index: dict[str, set[str]] = defaultdict(set)
            for person in self.people.values():
                index[person.name].add(person.identifier)
                index[person.unique_name].add(person.identifier)
            for identifier, alias in self.variants:
                index[alias].add(identifier)
            self._name_index = index
        return self._name_index


def load_register(people_csv: Path, names_csv: Path) -> Register:
    people: dict[str, RegisterPerson] = {}
    invalid: list[str] = []
    with people_csv.open(encoding="utf-8-sig", newline="") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            identifier = (row.get("identifier") or "").strip()
            name = (row.get("name") or "").strip()
            if not PERSON_ID.fullmatch(identifier) or not name:
                invalid.append(f"people.csv line {line}")
                continue
            external = {
                key.removeprefix(KEY_PREFIX): value.strip()
                for key, value in row.items()
                if key and key.startswith(KEY_PREFIX) and value and value.strip()
            }
            people[identifier] = RegisterPerson(
                identifier=identifier,
                name=name,
                unique_name=(row.get("unique_name") or "").strip() or name,
                external_ids=external,
            )
    variants: list[tuple[str, str]] = []
    with names_csv.open(encoding="utf-8-sig", newline="") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            identifier = (row.get("identifier") or "").strip()
            alias = (row.get("name") or "").strip()
            if not PERSON_ID.fullmatch(identifier) or not alias:
                invalid.append(f"names.csv line {line}")
                continue
            variants.append((identifier, alias))
    return Register(people=people, variants=variants, invalid_rows=invalid)


class UnmappedName(Exception):
    def __init__(self, name: str, role: str) -> None:
        super().__init__(f"{role} name {name!r} is not in the match registry")
        self.name = name
        self.role = role


class MatchIdentities:
    """Maps names used inside one match to Cricsheet identifiers via that match's registry."""

    def __init__(self, registry: dict[str, str]) -> None:
        self.registry = registry

    def resolve(self, name: str, role: str) -> str:
        identifier = self.registry.get(name)
        if identifier is None:
            raise UnmappedName(name, role)
        return identifier

    def resolve_optional(self, name: str | None) -> str | None:
        return None if name is None else self.registry.get(name)

    def invalid_identifiers(self) -> list[str]:
        return sorted(v for v in self.registry.values() if not PERSON_ID.fullmatch(v))
