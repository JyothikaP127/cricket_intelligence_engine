"""Build ``app/data/player_photos.json``: freely licensed player photos from Wikimedia Commons.

Usage (from ``backend/``, reads the local database, needs internet access)::

    python scripts/fetch_player_photos.py

How a photo is chosen, so that it can only belong to the right player:

1. For every player who appears in an imported match, take the ESPNcricinfo ID stored in
   ``person_identifiers`` (from the Cricsheet register).
2. Ask Wikidata for the person (``P31 = Q5``) whose "ESPNcricinfo player ID" (``P2697``) is
   exactly that ID. If the IDs point to more than one Wikidata item, the player is skipped.
3. Sanity check: the player's Cricsheet surname must appear in the item's English or
   multilingual ("mul") label or aliases (guards against a wrong ID on Wikidata). Failures are
   skipped and counted.
4. Use the item's "image" (``P18``) and read the file's licence from the Commons API. Only free
   licences are kept (CC BY / CC BY-SA / CC0 / public domain / Public Domain Mark / GODL-India);
   author, licence and file page are stored for attribution. GFDL-only files are skipped (the
   licence requires attaching its full text).

Nothing is guessed from names alone, and players without a match keep the initials avatar.
The output contains only IDs, URLs and attribution text (no image files are stored).
"""

import html
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import create_db_engine

OUTPUT = Path(__file__).resolve().parents[1] / "app" / "data" / "player_photos.json"
USER_AGENT = (
    "CricketIntelligence/1.0 (student project; "
    "https://github.com/JyothikaP127/cricket_intelligence_engine)"
)
SPARQL_URL = "https://query.wikidata.org/sparql"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
THUMB_WIDTH = 330  # one of Wikimedia's standard thumbnail widths
FREE_LICENCE = re.compile(
    r"^(cc[ -]by(-sa)?[ -]\d|cc0|public domain|pd\b|pd-|pdm|godl-india$)", re.IGNORECASE
)
GODL_URL = "https://data.gov.in/government-open-data-license-india"


def http_json(url: str, data: dict[str, str] | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data else None
    request = urllib.request.Request(  # noqa: S310 - fixed https URLs
        url, data=body, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:  # noqa: S310 - fixed https URLs
                return json.load(response)
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def fold(value: str) -> str:
    separated = re.sub(r"[^\w\s]", " ", value)  # apostrophes, hyphens (incl. curly quotes)
    ascii_text = unicodedata.normalize("NFKD", separated).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z ]", " ", ascii_text.lower())


def surname_matches(cricsheet_name: str, names: list[str]) -> bool:
    tokens = [t for t in fold(cricsheet_name).split() if t not in {"jnr", "snr", "jr", "sr"}]
    if not tokens:
        return False
    surname = tokens[-1]
    return any(surname in fold(n).split() for n in names)


def load_players() -> dict[str, tuple[str, list[str]]]:
    """person_id -> (name, cricinfo IDs), for players who appear in imported matches."""
    sql = text(
        """
        SELECT p.id, p.name, i.external_id
        FROM people p
        JOIN person_identifiers i ON i.person_id = p.id AND i.source LIKE 'cricinfo%'
        WHERE EXISTS (SELECT 1 FROM match_players mp WHERE mp.person_id = p.id)
        ORDER BY p.id, i.source
        """
    )
    players: dict[str, tuple[str, list[str]]] = {}
    engine = create_db_engine(get_settings())
    with engine.connect() as conn:
        for person_id, name, external_id in conn.execute(sql):
            players.setdefault(person_id, (name, []))[1].append(external_id.strip())
    return players


def query_wikidata(cricinfo_ids: list[str]) -> dict[str, dict]:
    """cricinfo ID -> {item: {label, aliases, images}} (several items possible)."""
    found: dict[str, dict] = {}
    for start in range(0, len(cricinfo_ids), 200):
        batch = cricinfo_ids[start : start + 200]
        values = " ".join(f'"{c}"' for c in batch if re.fullmatch(r"\d+", c))
        query = f"""
        SELECT ?cid ?item ?label (GROUP_CONCAT(DISTINCT ?alias; separator="|") AS ?aliases)
               (GROUP_CONCAT(DISTINCT STR(?image); separator="|") AS ?images)
        WHERE {{
          VALUES ?cid {{ {values} }}
          ?item wdt:P2697 ?cid ; wdt:P31 wd:Q5 .
          OPTIONAL {{ ?item rdfs:label ?label FILTER(LANG(?label) IN ("en", "mul")) }}
          OPTIONAL {{ ?item skos:altLabel ?alias FILTER(LANG(?alias) IN ("en", "mul")) }}
          OPTIONAL {{ ?item wdt:P18 ?image }}
        }} GROUP BY ?cid ?item ?label
        """
        result = http_json(SPARQL_URL, {"query": query, "format": "json"})
        for row in result["results"]["bindings"]:
            item = row["item"]["value"].rsplit("/", 1)[-1]
            entry = found.setdefault(row["cid"]["value"], {})
            data = entry.setdefault(item, {"names": set(), "images": set()})
            label = row.get("label", {}).get("value", "")
            aliases = row.get("aliases", {}).get("value", "").split("|")
            data["names"].update(n for n in [label, *aliases] if n)
            data["images"].update(i for i in row.get("images", {}).get("value", "").split("|") if i)
        print(f"  wikidata: {min(start + 200, len(cricinfo_ids))}/{len(cricinfo_ids)} IDs")
        time.sleep(1)
    return found


def commons_file(image_url: str) -> str:
    """'http://commons.wikimedia.org/wiki/Special:FilePath/A%20B.jpg' -> 'File:A B.jpg'."""
    return "File:" + urllib.parse.unquote(image_url.rsplit("/", 1)[-1])


def plain(value: str) -> str:
    stripped = re.sub(r"<[^>]+>", " ", html.unescape(value or ""))
    return re.sub(r"\s+", " ", stripped).strip()


def query_commons(files: list[str]) -> dict[str, dict]:
    info: dict[str, dict] = {}
    for start in range(0, len(files), 50):
        batch = files[start : start + 50]
        result = http_json(
            COMMONS_API,
            {
                "action": "query",
                "format": "json",
                "formatversion": "2",
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|mime",
                "iiurlwidth": str(THUMB_WIDTH),
                "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl|NonFree|UsageTerms",
                "titles": "|".join(batch),
            },
        )
        normalized = {n["to"]: n["from"] for n in result["query"].get("normalized", [])}
        for page in result["query"]["pages"]:
            title = normalized.get(page["title"], page["title"])
            if "imageinfo" in page:
                info[title] = page["imageinfo"][0]
        print(f"  commons: {min(start + 50, len(files))}/{len(files)} files")
        time.sleep(1)
    return info


def main() -> int:
    players = load_players()
    print(f"players with an ESPNcricinfo ID in imported matches: {len(players)}")
    all_ids = sorted({c for _, ids in players.values() for c in ids})
    wikidata = query_wikidata(all_ids)

    counts = {"no_wikidata": 0, "ambiguous": 0, "name_mismatch": 0, "no_image": 0}
    chosen: dict[str, dict] = {}
    for person_id, (name, ids) in players.items():
        items = {item: data for c in ids for item, data in wikidata.get(c, {}).items()}
        if not items:
            counts["no_wikidata"] += 1
            continue
        if len(items) > 1:
            counts["ambiguous"] += 1
            continue
        item, data = next(iter(items.items()))
        if not surname_matches(name, sorted(data["names"])):
            counts["name_mismatch"] += 1
            shown = sorted(data["names"])[:2]
            print(f"  skipped (name check): {person_id} {name!r} vs {shown} ({item})")
            continue
        if not data["images"]:
            counts["no_image"] += 1
            continue
        chosen[person_id] = {"wikidata": item, "file": commons_file(sorted(data["images"])[0])}

    # An image listed for several players is usually a team or action shot, not a portrait of
    # one person, so it is not attached to anyone.
    uses = Counter(c["file"] for c in chosen.values())
    shared = {pid for pid, c in chosen.items() if uses[c["file"]] > 1}
    for pid in sorted(shared):
        print(f"  skipped (image shared by several players): {pid} {chosen.pop(pid)['file']}")
    counts["shared_image"] = len(shared)

    commons = query_commons(sorted({c["file"] for c in chosen.values()}))
    photos: dict[str, dict] = {}
    rejected_licence = missing_file = 0
    for person_id, choice in sorted(chosen.items()):
        meta = commons.get(choice["file"])
        if meta is None or "thumburl" not in meta:
            missing_file += 1
            continue
        ext = meta.get("extmetadata", {})
        licence = plain(ext.get("LicenseShortName", {}).get("value", ""))
        non_free = ext.get("NonFree", {}).get("value", "").lower() == "true"
        if non_free or not FREE_LICENCE.match(licence):
            rejected_licence += 1
            print(f"  skipped (licence {licence or 'unknown'!r}): {person_id} {choice['file']}")
            continue
        licence_url = ext.get("LicenseUrl", {}).get("value") or None
        if licence.lower() == "godl-india":
            licence_url = licence_url or GODL_URL
        photos[person_id] = {
            "thumbnail_url": meta["thumburl"].split("?", 1)[0],
            "file_page_url": meta["descriptionurl"],
            "author": plain(ext.get("Artist", {}).get("value", ""))[:160] or None,
            "license": licence,
            "license_url": licence_url,
            "wikidata_id": choice["wikidata"],
        }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    document = {
        "source": "Wikimedia Commons, matched via Wikidata ESPNcricinfo player IDs (P2697)",
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "players": photos,
    }
    with OUTPUT.open("w", encoding="utf-8") as f:
        f.write("{\n")
        f.write(f'  "source": {json.dumps(document["source"])},\n')
        f.write(f'  "generated_at": {json.dumps(document["generated_at"])},\n')
        f.write('  "players": {\n')
        lines = [
            f"    {json.dumps(pid)}: {json.dumps(p, ensure_ascii=False)}"
            for pid, p in photos.items()
        ]
        f.write(",\n".join(lines))
        f.write("\n  }\n}\n")
    print(
        f"photos: {len(photos)} | no Wikidata item: {counts['no_wikidata']} | ambiguous: "
        f"{counts['ambiguous']} | name check failed: {counts['name_mismatch']} | no image: "
        f"{counts['no_image']} | shared image: {counts['shared_image']} | "
        f"non-free licence: {rejected_licence} | "
        f"file missing: {missing_file}"
    )
    print(f"wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
