"""Helpers that assemble Cricsheet-shaped raw directories from the real fixture files."""

import copy
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "cricsheet"
ARCHIVE_NAMES = ("tests_male_json", "odis_male_json", "t20s_male_json")

#: Every fixture match ID by archive, as checked in.
FIXTURE_IDS: dict[str, list[str]] = {
    name: sorted(p.stem for p in (FIXTURES / "matches" / name).glob("*.json"))
    for name in ARCHIVE_NAMES
}


def load_fixture(match_id: str) -> dict[str, Any]:
    for name in ARCHIVE_NAMES:
        path = FIXTURES / "matches" / name / f"{match_id}.json"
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
) -> Path:
    """Create ``root/cricsheet`` with the three archives and register files.

    ``members`` maps archive name -> {member name: bytes}; by default every checked-in fixture
    of that archive is included unchanged. Returns ``root`` (the DATA_RAW_DIR).
    """
    directory = root / "cricsheet"
    directory.mkdir(parents=True, exist_ok=True)
    for name in ARCHIVE_NAMES:
        contents = (members or {}).get(name)
        if contents is None:
            contents = {f"{mid}.json": fixture_bytes(mid) for mid in FIXTURE_IDS[name]}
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
