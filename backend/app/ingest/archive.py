"""Safe reading and validation of downloaded Cricsheet files.

Archives are never extracted to disk: match JSON is read member-by-member straight from the zip,
and only member names matching ``<digits>.json`` are ever opened. That removes path-traversal
risk entirely and keeps memory to one match at a time.
"""

import csv
import io
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from app.ingest.sources import SourceFile

MATCH_MEMBER = re.compile(r"[0-9]{1,12}\.json")
KNOWN_EXTRA_MEMBERS = {"README.txt", "LICENSE.txt"}
MAX_MEMBER_BYTES = 50_000_000
MAX_COMPRESSION_RATIO = 200


class ArchiveError(Exception):
    """A file is not a valid Cricsheet archive or register CSV."""


@dataclass
class ArchiveInventory:
    path: Path
    match_members: list[str] = field(default_factory=list)
    unexpected_members: list[str] = field(default_factory=list)
    has_readme: bool = False
    uncompressed_bytes: int = 0


def _is_unsafe_name(name: str) -> bool:
    return (
        name.startswith(("/", "\\"))
        or "\\" in name
        or ".." in name.split("/")
        or (len(name) > 1 and name[1] == ":")
    )


def inspect_archive(path: Path, *, check_crc: bool = True) -> ArchiveInventory:
    """Validate a match archive and list its members. Raises ``ArchiveError``."""
    if not zipfile.is_zipfile(path):
        raise ArchiveError(f"{path.name} is not a zip archive")
    inventory = ArchiveInventory(path=path)
    try:
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                name = info.filename
                if _is_unsafe_name(name):
                    raise ArchiveError(f"{path.name} contains an unsafe member path: {name!r}")
                if info.is_dir():
                    inventory.unexpected_members.append(name)
                    continue
                if info.file_size > MAX_MEMBER_BYTES or (
                    info.compress_size
                    and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO
                ):
                    raise ArchiveError(f"{path.name} member {name!r} has a suspicious size")
                inventory.uncompressed_bytes += info.file_size
                if MATCH_MEMBER.fullmatch(name):
                    inventory.match_members.append(name)
                elif name in KNOWN_EXTRA_MEMBERS:
                    inventory.has_readme = inventory.has_readme or name == "README.txt"
                else:
                    inventory.unexpected_members.append(name)
            if check_crc and (bad := archive.testzip()) is not None:
                raise ArchiveError(f"{path.name} is corrupt (CRC error in {bad!r})")
    except zipfile.BadZipFile as exc:
        raise ArchiveError(f"{path.name} is corrupt: {exc}") from None
    if not inventory.match_members:
        raise ArchiveError(f"{path.name} contains no match JSON files")
    inventory.match_members.sort(key=lambda n: int(n.removesuffix(".json")))
    return inventory


def iter_match_bytes(path: Path, members: list[str]) -> Iterator[tuple[str, bytes]]:
    """Yield ``(member_name, raw_bytes)`` for the given validated members, one at a time."""
    with zipfile.ZipFile(path) as archive:
        for name in members:
            if not MATCH_MEMBER.fullmatch(name):  # defence in depth
                raise ArchiveError(f"Refusing to read unexpected member {name!r}")
            with archive.open(name) as handle:
                yield name, handle.read(MAX_MEMBER_BYTES + 1)


def validate_csv(source: SourceFile, path: Path) -> int:
    """Validate a register CSV (UTF-8, required header columns, consistent rows).

    Returns the number of data rows. Raises ``ArchiveError``.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ArchiveError(f"{path.name} is not valid UTF-8") from None
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header:
        raise ArchiveError(f"{path.name} is empty")
    missing = [c for c in source.required_columns if c not in header]
    if missing:
        raise ArchiveError(f"{path.name} is missing required columns: {', '.join(missing)}")
    rows = 0
    for line_number, row in enumerate(reader, start=2):
        if len(row) != len(header):
            raise ArchiveError(f"{path.name} line {line_number} has {len(row)} fields")
        rows += 1
    if rows == 0:
        raise ArchiveError(f"{path.name} has no data rows")
    return rows


def validate_source_file(source: SourceFile, path: Path) -> str:
    """Validate a downloaded file; returns a short description. Raises ``ArchiveError``."""
    if source.kind == "archive":
        inventory = inspect_archive(path)
        return f"{len(inventory.match_members)} match files"
    return f"{validate_csv(source, path)} rows"
