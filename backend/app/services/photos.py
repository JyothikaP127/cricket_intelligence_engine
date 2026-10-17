"""Player photos: freely licensed Wikimedia Commons images matched to players by ID.

The data file is built by ``scripts/fetch_player_photos.py``: a photo is only attached when the
player's ESPNcricinfo ID (from the Cricsheet register) is exactly the ID recorded on one Wikidata
person item, whose image has a free licence. Players without such a match have no photo (the
frontend shows initials instead). Nothing is fetched at request time.
"""

import json
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "player_photos.json"


@lru_cache(maxsize=1)
def _photos() -> dict[str, dict]:
    try:
        document = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return document.get("players", {})


def photo_for(person_id: str) -> dict | None:
    """Photo and attribution for a Cricsheet person ID, or None when there is no verified one."""
    return _photos().get(person_id)
