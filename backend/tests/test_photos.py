"""Player photo data (built by scripts/fetch_player_photos.py) and its lookup service."""

import json
import re
from collections import Counter

from app.schemas.stats import PlayerPhoto
from app.services import photos

FREE = re.compile(r"^(cc[ -]by(-sa)?[ -]\d|cc0|public domain|pd|godl-india$)", re.IGNORECASE)


def test_photo_data_file_only_has_free_attributed_wikimedia_images() -> None:
    document = json.loads(photos.DATA_FILE.read_text(encoding="utf-8"))
    players = document["players"]
    assert "Wikimedia Commons" in document["source"] and len(players) > 100
    for person_id, entry in players.items():
        assert re.fullmatch(r"[0-9a-f]{8}", person_id), person_id
        photo = PlayerPhoto.model_validate(entry)  # every entry fits the API schema
        assert re.match(r"https://(thumb|upload)\.wikimedia\.org/", photo.thumbnail_url)
        assert "?" not in photo.thumbnail_url  # no tracking parameters
        assert photo.file_page_url.startswith("https://commons.wikimedia.org/wiki/File:")
        assert FREE.match(photo.license), (person_id, photo.license)
        assert re.fullmatch(r"Q\d+", photo.wikidata_id)


def test_each_photo_and_wikidata_item_belongs_to_one_player_only() -> None:
    players = json.loads(photos.DATA_FILE.read_text(encoding="utf-8"))["players"].values()
    for key in ("file_page_url", "wikidata_id"):
        shared = [v for v, n in Counter(p[key] for p in players).items() if n > 1]
        assert shared == [], (key, shared)


def test_photo_for_returns_entry_or_none(monkeypatch) -> None:
    entry = {
        "thumbnail_url": "https://upload.wikimedia.org/x.jpg",
        "file_page_url": "https://commons.wikimedia.org/wiki/File:X.jpg",
        "author": "A Photographer",
        "license": "CC BY-SA 4.0",
        "license_url": "https://creativecommons.org/licenses/by-sa/4.0",
        "wikidata_id": "Q1",
    }
    monkeypatch.setattr(photos, "_photos", lambda: {"aaaa0001": entry})
    assert photos.photo_for("aaaa0001") == entry
    assert photos.photo_for("bbbb0002") is None
