"""Helpers that assemble Cricsheet-shaped raw directories from the real fixture files."""

import copy
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "cricsheet"
ARCHIVE_NAMES = ("tests_male_json", "odis_male_json", "t20s_male_json", "ipl_male_json")

#: Default fixture match IDs by archive (used by the ingestion tests).
FIXTURE_IDS: dict[str, list[str]] = {
    name: sorted(p.stem for p in (FIXTURES / "matches" / name).glob("*.json"))
    for name in ARCHIVE_NAMES
}
#: Additional real matches for statistics edge cases (see fixtures/cricsheet/README.md).
EXTRA_FIXTURE_IDS: dict[str, list[str]] = {
    name: sorted(p.stem for p in (FIXTURES / "matches_extra" / name).glob("*.json"))
    for name in ARCHIVE_NAMES
}
#: Rows in the fixture people.csv (covers both fixture sets).
FIXTURE_PEOPLE = sum(1 for _ in (FIXTURES / "register" / "people.csv").open(encoding="utf-8")) - 1


def load_fixture(match_id: str) -> dict[str, Any]:
    for folder in ("matches", "matches_extra"):
        for name in ARCHIVE_NAMES:
            path = FIXTURES / folder / name / f"{match_id}.json"
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
    raise KeyError(match_id)


def fixture_bytes(match_id: str) -> bytes:
    return json.dumps(load_fixture(match_id)).encode("utf-8")


def derived(match_id: str, change: Callable[[dict[str, Any]], None]) -> bytes:
    """A real fixture with one deliberate change applied (for invalid-input tests)."""
    data = copy.deepcopy(load_fixture(match_id))
    change(data)
    return json.dumps(data).encode("utf-8")


def build_raw_dir(
    root: Path,
    *,
    members: dict[str, dict[str, bytes]] | None = None,
    include_readme: bool = True,
    include_register: bool = True,
    include_extra: bool = False,
) -> Path:
    """Create ``root/cricsheet`` with the four archives and register files.

    ``members`` maps archive name -> {member name: bytes}; by default every checked-in fixture
    of that archive is included unchanged. Returns ``root`` (the DATA_RAW_DIR).
    """
    directory = root / "cricsheet"
    directory.mkdir(parents=True, exist_ok=True)
    for name in ARCHIVE_NAMES:
        contents = (members or {}).get(name)
        if contents is None:
            ids = FIXTURE_IDS[name] + (EXTRA_FIXTURE_IDS[name] if include_extra else [])
            contents = {f"{mid}.json": fixture_bytes(mid) for mid in ids}
        with zipfile.ZipFile(directory / f"{name}.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            for member, data in contents.items():
                archive.writestr(member, data)
            if include_readme:
                archive.write(FIXTURES / "readme" / f"{name}.txt", "README.txt")
            archive.write(FIXTURES / "LICENSE.txt", "LICENSE.txt")
    if include_register:
        for csv_name in ("people.csv", "names.csv"):
            (directory / csv_name).write_bytes((FIXTURES / "register" / csv_name).read_bytes())
    return root
