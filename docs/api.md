# Cricket Intelligence API (v1)

Base path: `/api/v1`. Interactive documentation: `/docs` (Swagger UI) and `/redoc`; the schema is
`/openapi.json` (enabled by default except in production). All endpoints are `GET`, read-only,
and return JSON.

Statistics come from the imported **Cricsheet** ball-by-ball data (men's international Test, ODI
and T20I; locally matches starting **2023-01-01 or later**). They are **not complete career
records**. Every statistics response includes `coverage` (imported matches per format with first
and last start dates, plus known gaps such as the withheld Afghanistan matches) and `source`
(Cricsheet attribution and the ODC-BY 1.0 licence link). Definitions of every number:
[statistics-definitions.md](statistics-definitions.md).

## Conventions

| Topic | Rule |
|---|---|
| Player IDs | Stable 8-character Cricsheet IDs (e.g. `ba607b88`). Names are not unique (25 short names are shared by different players in the 2023+ data), so always use `id` |
| Match IDs | Cricsheet match IDs (e.g. `1384429`) |
| Team / venue IDs | Integer IDs of this database; look them up with `/teams` and `/venues` |
| `format` | `test`, `odi` or `t20i` (lower case; anything else is 422) |
| Dates | `from` / `to` are match **start** dates, `YYYY-MM-DD`, inclusive; `to` earlier than `from` is 422 |
| Missing values | `null` means "not available / cannot be calculated" (e.g. an average with no dismissals). Counts are integers; 0 means it did not happen in the covered matches |
| Formats | Never mixed, except an explicit `combined=true` on `/players/{id}/stats` (labelled `format: "all"`) |
| Pagination | `page` (≥ 1, default 1) and `page_size` (1–100, default 20). Responses include `pagination: {page, page_size, total, total_pages, has_next}`. A page past the end returns `items: []` with the true `total` |
| Unknown / repeated parameters | Rejected with 422 (`unknown_parameter`, `repeated_parameter`) on every endpoint |
| Filters echo | Statistics responses return the applied `filters`, including team and venue names |

## Errors

Every error uses one envelope and carries the request ID (also in the `X-Request-ID` header;
send your own `X-Request-ID` to correlate):

```json
{"error": {"code": "player_not_found", "message": "No player with ID ffffffff.", "request_id": "…"}}
```

| Status | Codes |
|---|---|
| 404 | `player_not_found`, `match_not_found`, `not_found` (unknown path) |
| 422 | `validation_error` (bad type/enum/range; `details` lists `loc`, `msg`, `type`), `unknown_parameter`, `repeated_parameter`, `invalid_date_range`, `format_required`, `invalid_filter`, `unknown_team`, `unknown_venue`, `same_player`, `phase_not_available`, `invalid_query` |
| 503 | `database_unavailable` (connection failure; no driver details are returned), `database_not_configured` |
| 500 | `internal_error` (details only in server logs) |

## Endpoints

### Players

| Endpoint | Purpose |
|---|---|
| `GET /players?q=` | Search players |
| `GET /players/{player_id}` | Profile |
| `GET /players/{player_id}/stats` | Batting, bowling, fielding, team record |
| `GET /players/{player_id}/matches` | Paged match history with per-match performances |
| `GET /players/{player_id}/form` | Recent form (last N matches in one format) |
| `GET /players/{player_id}/splits/{by}` | Splits by `opponent`, `venue`, `innings`, `year`, `phase` |

**Search** — `q` (2–100 characters) matches the Cricsheet ID, external IDs from the register
(e.g. Cricinfo `253802`), the display name and every alias (scorecard names like `V Kohli` and
full names like `Virat Kohli`), case-insensitively. Results rank exact matches first, then
prefixes, then substrings, then by number of imported matches; each result says what matched
(`matched_on`, `matched_value`, `match_quality`). `played_only` (default `true`) limits results to
people with imported matches (the register also contains officials and older players).

```http
GET /api/v1/players?q=virat%20kohli
→ {"query": "virat kohli", "items": [{"id": "ba607b88", "unique_name": "V Kohli",
    "matched_on": "alias", "matched_value": "Virat Kohli", "match_quality": "exact",
    "formats": ["odi", "t20i", "test"], "matches": 77, "last_match_date": "…"}], "pagination": {…}}
```

**Profile** — `id`, `name`, `unique_name`, `aliases`, external `identifiers`, and `formats`
played (matches, first/last match date, teams) within the imported data.

**Statistics** — filters: `format`, `from`, `to`, `opponent`, `venue`, `innings` (1–4),
`combined`.
- With `format`: one entry in `results`.
- Without `format`: one entry **per format** (test, odi, t20i), never mixed.
- `combined=true` (without `format`): one explicit all-format total, `format: "all"`.
- Each entry has `sample` (matches, batting/bowling innings, first/last match date), `batting`,
  `bowling`, `fielding` and `team_record` (the player's team results, kept separate from
  individual numbers).
- **Opponent split / head-to-head against a team:** `opponent={team_id}`. **Venue split:**
  `venue={venue_id}` (or `/splits/venue`).

```http
GET /api/v1/players/ba607b88/stats?format=odi&from=2023-01-01&to=2023-12-31
```

**Match history** — same filters (`format` optional: without it every format is listed, each
item labelled), `order` = `newest_first` (default) or `oldest_first`, and pagination. Each item:
`match_id`, `format`, `start_date`, `team`, `opponent`, `venue`, `team_result`, `batting` and
`bowling` per innings, and `did_not_bat` / `did_not_bowl` flags (an empty batting list means did
not bat, not a score of 0).

**Recent form** — `format` (required), `limit` (1–50, default 10), optional `from`, `to`,
`opponent`, `venue`. Returns the most recent `limit` matches **oldest first** (`order:
"oldest_first"`).

**Splits** — `by` is `opponent`, `venue`, `innings`, `year` or `phase`; `format` is required. Rows
have `key` (team/venue ID, innings number, year or phase), `label` and `batting` / `bowling`.
Phases are fixed over ranges: ODI 1–10 / 11–40 / 41–50, T20I 1–6 / 7–15 / 16–20. For Tests
`available` is `false` with a `note` (phases are not defined).

### Comparison and matchups

| Endpoint | Purpose |
|---|---|
| `GET /compare?player_a=&player_b=&format=` | Two players under one shared set of filters |
| `GET /matchups?batter=&bowler=&format=` | Batter v bowler |

**Comparison contract (shared filters).**
- `format` (required, single format), `from`, `to`, `opponent`, `venue`, `innings` and `phase`
  are given **once** and applied to **both** players. Internally one `StatsFilter` object is
  built and passed to both sides (tested).
- There are no per-player filter parameters. Anything else (e.g. `format_b`, `from_a`,
  `combined`, or `format` given twice) is rejected with 422. This makes a mixed-format or
  mismatched-date comparison impossible.
- The response echoes the applied `filters`. Each of the two `players` entries has its `sample`
  (qualifying matches, batting/bowling innings, first/last match date) so differences in sample
  size are visible. `notes` flags players with no qualifying matches or small samples.
- A player with no qualifying data gets zero counts and `null` rates; nothing is invented.
- `phase` (`powerplay` / `middle` / `death`) requires `odi` or `t20i`. With a phase, `fielding` is
  `null` because fielding is not phase-specific.
- The same player on both sides is rejected (`same_player`). An unknown player gives 404 (whichever
  side it is).

```http
GET /api/v1/compare?player_a=ba607b88&player_b=a343262c&format=odi&from=2023-01-01&to=2024-12-31
→ {"filters": {"format": "odi", "from": "2023-01-01", "to": "2024-12-31", "opponent": null, …},
   "players": [{"player": {"id": "ba607b88", "name": "V Kohli"}, "sample": {"matches": 29, …},
                "batting": {…}, "bowling": {…}, "fielding": {…}, "team_record": {…}},
               {"player": {"id": "a343262c", "name": "JE Root"}, "sample": {"matches": 12, …}, …}],
   "notes": [], "coverage": {…}, "source": {…}}
```

**Matchups** — `batter`, `bowler`, `format` (required), optional `from`, `to`, `venue`,
`innings`. Counts deliveries from that bowler to that batter in regular innings (`balls_faced`
excludes wides); `dismissals` counts only dismissals credited to the bowler.

### Matches, teams, venues, coverage

| Endpoint | Purpose |
|---|---|
| `GET /matches` | Search/list matches: `format`, `from`, `to`, `team`, `venue`, `season` (e.g. `2024`, `2023/24`), `order`, pagination. Ordered by start date then ID (stable paging) |
| `GET /matches/{match_id}` | Metadata, result text, toss, squads and full scorecards (batting, bowling, extras, fall of wickets; super overs flagged) from the same engine as player statistics |
| `GET /teams?q=` | Team IDs, match counts, formats |
| `GET /venues?q=` | Venue IDs (name, city, Cricsheet venue ID when known), match counts |
| `GET /coverage` | Dataset coverage per format, limitations and attribution |

```http
GET /api/v1/matches?format=odi&team=13&season=2023/24&page_size=10
GET /api/v1/matches/1384429
→ {"id": "1384429", "result": "Bangladesh won by 3 wickets", "innings": [
    {"batting_team": {"name": "Sri Lanka"}, "total": 279, "wickets": 10, "overs": "49.3", …},
    {"batting_team": {"name": "Bangladesh"}, "total": 282, "wickets": 7, "overs": "41.1", …}]}
```

### Meta and health

`GET /api/v1` returns the API version and `data_source` (Cricsheet attribution); `GET /health`
and `GET /health/ready` are unchanged from Phase 2.

## Performance

Measured on the local 2023+ database (2,627 matches, 941,697 deliveries), warm, median of three:

| Request | Time |
|---|---|
| search, profile, matchup, match list (100 rows), match detail | 0.01–0.06 s |
| `/stats?format=test` for the heaviest Test player | ~0.5 s |
| `/stats` (all three formats) for the same player | ~1.3 s |
| `/compare` (two Test players) | ~1.1 s |
| `/matches` history page (20 items), `/form` | 0.2–0.3 s |

Every endpoint issues a fixed, small number of queries regardless of page size or innings count
(tested). Player search scans the 26.5k-row alias table (~20 ms); listing and match lookups use
existing indexes (< 1 ms). No caching was added because these timings do not need it.

## Testing locally

```bash
cd backend
python -m pytest tests/test_api_stats.py   # API against real fixtures in TEST_DATABASE_URL
python -m pytest tests/test_api_params.py  # validation and error behaviour (no database)
python -m uvicorn app.main:create_app --factory --reload   # then open http://localhost:8000/docs
```
