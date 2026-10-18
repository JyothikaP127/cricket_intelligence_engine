"""Official Cricsheet source files used by the pipeline.

Verified against https://cricsheet.org/downloads/ and https://cricsheet.org/register/ on
2026-10-16 (IPL archive: 2026-10-18). Licence: Open Data Commons Attribution License 1.0 (https://cricsheet.org/licensing/).
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

ATTRIBUTION = (
    "Ball-by-ball data from Cricsheet (https://cricsheet.org), licensed under the "
    "Open Data Commons Attribution License 1.0 (http://opendatacommons.org/licenses/by/1.0/)."
)
LICENCE_URL = "http://opendatacommons.org/licenses/by/1.0/"

#: Directory (under DATA_RAW_DIR) that holds Cricsheet downloads and their manifest.
RAW_SUBDIR = "cricsheet"


class MatchFormat(StrEnum):
    TEST = "TEST"
    ODI = "ODI"
    T20I = "T20I"
    IPL = "IPL"  # Indian Premier League (franchise T20); never part of international totals


#: Men's international formats. "All formats" (combined totals, unfiltered lists) means these
#: three only; IPL is shown only when it is selected explicitly.
INTERNATIONAL_FORMATS: tuple[MatchFormat, ...] = (
    MatchFormat.TEST,
    MatchFormat.ODI,
    MatchFormat.T20I,
)

#: ``info.event.name`` required for a match to count as IPL.
IPL_EVENT_NAME = "Indian Premier League"


SourceKind = Literal["archive", "csv"]


@dataclass(frozen=True)
class SourceFile:
    key: str
    path: str  # URL path relative to the Cricsheet base URL
    kind: SourceKind
    max_bytes: int
    format: MatchFormat | None = None
    required_columns: tuple[str, ...] = ()

    @property
    def filename(self) -> str:
        return self.path.rsplit("/", 1)[-1]


ARCHIVES: dict[MatchFormat, SourceFile] = {
    MatchFormat.TEST: SourceFile(
        "tests", "downloads/tests_male_json.zip", "archive", 200_000_000, MatchFormat.TEST
    ),
    MatchFormat.ODI: SourceFile(
        "odis", "downloads/odis_male_json.zip", "archive", 200_000_000, MatchFormat.ODI
    ),
    MatchFormat.T20I: SourceFile(
        "t20is", "downloads/t20s_male_json.zip", "archive", 200_000_000, MatchFormat.T20I
    ),
    MatchFormat.IPL: SourceFile(
        "ipl", "downloads/ipl_male_json.zip", "archive", 100_000_000, MatchFormat.IPL
    ),
}

PEOPLE = SourceFile(
    "people",
    "register/people.csv",
    "csv",
    50_000_000,
    required_columns=("identifier", "name", "unique_name"),
)
NAMES = SourceFile(
    "names", "register/names.csv", "csv", 20_000_000, required_columns=("identifier", "name")
)

REGISTER_FILES = (PEOPLE, NAMES)


def sources_for(formats: list[MatchFormat]) -> list[SourceFile]:
    return [ARCHIVES[f] for f in formats] + list(REGISTER_FILES)
