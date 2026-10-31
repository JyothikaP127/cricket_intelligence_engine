# Cricket Atlas API reference (v1)

The backend behind the Cricket Atlas website. It still identifies itself as "Cricket Intelligence
API", the project's original name, in `GET /api/v1`, `/health` and the OpenAPI title.

Base path: `/api/v1`. Interactive documentation: `/docs` (Swagger UI) and `/redoc`; the schema is
`/openapi.json` (enabled by default except in production). All statistics endpoints are public,
read-only `GET`s returning JSON; only the [account endpoints](#accounts) (`/auth/*`, `/me/*`)
change data, and they require a session.

Statistics come from the imported **Cricsheet** ball-by-ball data (men's international Test, ODI
and T20I, plus the men's Indian Premier League as the separate format `ipl`; imported with a
target start date of **2000-01-01**, but Cricsheet's data starts later
for each format — see `coverage`). They are **not complete career records**. Every statistics response includes `coverage` (imported matches per format with first
and last start dates, plus known gaps such as the withheld Afghanistan matches) and `source`
(Cricsheet attribution and the ODC-BY 1.0 licence link). Definitions of every number:
[statistics-definitions.md](statistics-definitions.md).

## Conventions

| Topic | Rule |
|---|---|
| Player IDs | Stable 8-character Cricsheet IDs (e.g. `ba607b88`). Names are not unique (48 short names are shared by different players in the imported 2000+ data), so always use `id` |
| Match IDs | Cricsheet match IDs (e.g. `1384429`) |
| Team / venue IDs | Integer IDs of this database; look them up with `/teams` and `/venues` |
| `format` | `test`, `odi`, `t20i` or `ipl` (lower case; anything else is 422) |
| IPL | A separate format, **never** part of "all formats": responses without `format`, `combined=true` totals and the unfiltered matches list cover Test, ODI and T20I only. Use `format=ipl` |
| `season` | Statistics and comparisons: an IPL season (integer year from 2008, the year it was played), **only with `format=ipl`** (else 422 `season_requires_ipl`) and not together with `from`/`to` (422 `invalid_filter`). It is applied as that calendar year's dates; responses echo `season` and the dates |
| Dates | `from` / `to` are match **start** dates, `YYYY-MM-DD`, inclusive; `to` earlier than `from` is 422 |
| Missing values | `null` means "not available / cannot be calculated" (e.g. an average with no dismissals). Counts are integers; 0 means it did not happen in the covered matches |
| Formats | Never mixed, except an explicit `combined=true` on `/players/{id}/stats` (labelled `format: "all"`; international formats only) |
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
| 401 | `not_authenticated`, `session_expired`, `session_revoked`, `invalid_credentials` (accounts only) |
| 403 | `csrf_failed`, `origin_not_allowed` (accounts only) |
| 404 | `player_not_found`, `match_not_found`, `comparison_not_found`, `not_found` (unknown path) |
| 409 | `email_taken`, `limit_reached` (accounts only) |
| 422 | `validation_error` (bad type/enum/range; `details` lists `loc`, `msg`, `type`), `unknown_parameter`, `repeated_parameter`, `invalid_date_range`, `format_required`, `invalid_filter`, `unknown_team`, `unknown_venue`, `same_player`, `phase_not_available`, `invalid_query`, `weak_password` (`details` lists each rule broken) |
| 429 | `too_many_attempts` (login/registration rate limit; `Retry-After` header in seconds) |
| 503 | `database_unavailable` (connection failure; no driver details are returned), `database_not_configured`, `similarity_unavailable` (similarity features not built yet) |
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
played (matches, first/last match date, `teams` names and `team_refs` with team IDs for the
`team` filter) within the imported data. Formats are ordered Test, ODI, T20I, IPL.

**Photos** — search results, profiles, comparison sides (`players[].photo`), Similar Players
results (`results[].photo`) and favourites carry an optional `photo`. It is `null` when there is
no verified photo; the website then shows the player's initials. Otherwise it contains
`thumbnail_url` (a 330 px Wikimedia thumbnail), `file_page_url` (the Commons file page),
`author`, `license`, `license_url`, `wikidata_id` and `source` (`"Wikimedia Commons"`). Show
the author and licence wherever the photo is used. Photos are matched by ESPNcricinfo ID only;
see [data-sources.md](data-sources.md#9-player-photos).

**Statistics** — filters: `format`, `from`, `to`, `season` (IPL only), `opponent`, `team`,
`venue`, `innings` (1–4), `combined`.
- With `format`: one entry in `results` (`format=ipl` for IPL statistics).
- Without `format`: one entry **per international format** (test, odi, t20i), never mixed; IPL
  is not included.
- `combined=true` (without `format`): one explicit international total (Test + ODI + T20I,
  never IPL), `format: "all"`.
- `team={team_id}` (needs `format`): only matches the player played **for** that team, e.g. one
  IPL franchise under the name recorded at the time (`opponent` is the team played against).
- Each entry has `sample` (matches, batting/bowling innings, first/last match date), `batting`,
  `bowling`, `fielding` and `team_record` (the player's team results, kept separate from
  individual numbers).
- **Opponent split / head-to-head against a team:** `opponent={team_id}`. **Venue split:**
  `venue={venue_id}` (or `/splits/venue`).

```http
GET /api/v1/players/ba607b88/stats?format=odi&from=2023-01-01&to=2023-12-31
GET /api/v1/players/ba607b88/stats?format=ipl&season=2016&team=7
```

**Match history** — same filters, including `team` (`format` optional: without it the three
international formats are listed, each item labelled; IPL matches need `format=ipl`), `order` = `newest_first` (default) or `oldest_first`, and pagination. Each item:
`match_id`, `format`, `start_date`, `team`, `opponent`, `venue`, `team_result`, `batting` and
`bowling` per innings, and `did_not_bat` / `did_not_bowl` flags (an empty batting list means did
not bat, not a score of 0).

**Recent form** — `format` (required), `limit` (1–50, default 10), optional `from`, `to`,
`opponent`, `venue`. Returns the most recent `limit` matches **oldest first** (`order:
"oldest_first"`).

**Splits** — `by` is `opponent`, `venue`, `innings`, `year` or `phase`; `format` is required. Rows
have `key` (team/venue ID, innings number, year or phase), `label` and `batting` / `bowling`.
Phases are fixed over ranges: ODI 1–10 / 11–40 / 41–50, T20I and IPL 1–6 / 7–15 / 16–20. For Tests
`available` is `false` with a `note` (phases are not defined).

### Similar players

`GET /players/{player_id}/similar?format=odi` — the most similar players in one format, with an
explanation of which metrics are close and which differ. Method and limitations:
[statistics-definitions.md §14](statistics-definitions.md#14-player-similarity-phase-8).

| Parameter | Rules |
|---|---|
| `format` | Required: `test`, `odi` or `t20i` |
| `profile` | `batting`, `bowling` or `allround`. Default: the player's main role in that format (if they meet both minimums, whichever has more balls faced or bowled) |
| `limit` | 1–25 (default 10) |
| `min_innings` | Optional; raises the innings minimum (values below the default of 10 → 422 `invalid_filter`) |

The response contains `player`, `format`, `profile`, `available_profiles` (profiles the player
qualifies for), `eligible` and `reasons` (why not, e.g. "4 batting innings (minimum 10)"),
`sample`, `minimum_sample`, `pool_size`, `features` (the player's value, pool mean and SD for each
feature), `results` and `method`/`interpretation` text. Each result has `rank`, `player`,
`similarity_score` (0–100), `rms_difference`, `cosine_similarity`, `sample`, `metrics` (both
players' values and the gap in SDs), `closest_metrics`, `largest_differences` and a plain-language
`explanation`. `features_built_at` and `features_stale` say when the derived features were built
and whether matches were imported since. All imported matches of the format are used (no date
filters).

```text
GET /api/v1/players/ba607b88/similar?format=odi&limit=3
→ {"profile": "batting", "eligible": true, "pool_size": …, "results": [
     {"rank": 1, "player": {"id": "…", "name": "…"}, "similarity_score": …, "rms_difference": …,
      "explanation": "Closest on … Largest gap: …", …}, …]}
```

A player below the minimum sample gets `200` with `eligible: false`, `reasons`, and
`results: []` (never invented neighbours). Unknown player → 404 `player_not_found`.

### Comparison and matchups

| Endpoint | Purpose |
|---|---|
| `GET /compare?player_a=&player_b=&format=` | Two players under one shared set of filters |
| `GET /matchups?batter=&bowler=&format=` | Batter v bowler (summary + match-by-match) |

**Comparison contract (shared filters).**
- `format` (required, single format; `ipl` for IPL comparisons), `from`, `to`, `season` (IPL
  only), `opponent`, `venue`, `innings` and `phase` are given **once** and applied to **both**
  players. An IPL comparison only ever uses IPL matches. Saved comparisons store dates, so the
  website saves an IPL season as that year's `from`/`to`. Internally one `StatsFilter` object is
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

**Matchups (batter v bowler)** — every delivery `bowler` bowled to `batter` while the batter was
on strike, in **one** format. Definitions: [statistics-definitions.md §9a](statistics-definitions.md#9a-batter-v-bowler).

- Parameters: `batter`, `bowler` (8-hex Cricsheet IDs; pattern-checked → 422 `validation_error`,
  unknown → 404 `player_not_found`, the same player twice → 422 `same_player`), `format` (`test`,
  `odi`, `t20i` or `ipl`; missing → 422 `format_required`), optional `from`/`to` (match start
  date) **or** `season` (IPL only), `opponent` (the batter's opponent = the bowler's team),
  `venue`, `innings` (1-4) and `phase` (`powerplay`/`middle`/`death`; not for Tests → 422
  `phase_not_available`). Unknown or repeated parameters are rejected (422), as everywhere.
- **No combined option.** There is no `all`/`combined` value, so IPL deliveries can never be added
  to international ones; `format=t20i` uses T20 internationals only.
- Response: `batter`, `bowler` and their verified photos (`batter_photo`, `bowler_photo`, or
  `null`), echoed `filters`, `sample` (matches, innings, balls faced, deliveries, first/last date,
  `super_over_deliveries_excluded`), `batting` (runs off the bat, balls faced, strike rate, 4s, 6s,
  dots, dot-ball %, average), `bowling` (deliveries, legal balls, overs, runs conceded, wickets,
  economy, average, strike rate, wides, no-balls, dots, dot-ball %, and `extras_not_charged`:
  byes, leg-byes, penalty runs), `dismissals` (`credited_to_bowler`, `by_kind`, and
  `not_credited`, e.g. run outs, which are never wickets), `matches` (the same figures per match
  and per innings, newest first, with teams and venue), `notes` (no meetings, small sample under
  30 balls, excluded super-over balls, non-credited dismissals), `coverage` and `source`.
- `stats` is the earlier compact summary, unchanged and kept for compatibility.
- Two players who never met get `200` with zero counts, `null` rates, `matches: []` and a note.
- Performance: only the deliveries between the two players are read. PostgreSQL combines the
  existing `ix_deliveries_batter_id` and `ix_deliveries_bowler_id` indexes (BitmapAnd), so the
  delivery query takes 2–5 ms even for Kohli v Anderson (43k and 49k rows on each index); no new
  index was needed. A request issues at most 13 queries whatever the number of matches.

```http
GET /api/v1/matchups?batter=ba607b88&bowler=d12143bf&format=test
→ {"batter": {"name": "V Kohli"}, "bowler": {"name": "JM Anderson"},
   "sample": {"matches": 23, "innings": 36, "balls_faced": 710, …},
   "batting": {"runs": 305, "balls_faced": 710, "strike_rate": 42.96, "fours": 39, …},
   "bowling": {"overs": "118.2", "runs_conceded": 305, "wickets": 7, "economy": 2.58, …},
   "dismissals": {"credited_to_bowler": 7, "by_kind": {"caught": 7}, "not_credited": {}},
   "matches": [{"match_id": "1320741", "start_date": "2022-07-01", "innings": […], …}, …]}
```

### Matches, teams, venues, coverage

| Endpoint | Purpose |
|---|---|
| `GET /matches` | Search/list matches: `format`, `from`, `to`, `team`, `venue`, `season` (e.g. `2024`, `2023/24`; with `format=ipl` the year played, e.g. `2020`), `order`, pagination. Without `format` only international matches are listed. Ordered by start date then ID (stable paging). IPL items show `season` as the year played |
| `GET /matches/{match_id}` | Metadata, result text, toss, squads and full scorecards (batting, bowling, extras, fall of wickets; super overs flagged) from the same engine as player statistics |
| `GET /teams?q=&format=` | Team IDs, match counts, formats; `format=ipl` lists the IPL franchises (names as recorded; renamed franchises are separate teams) |
| `GET /venues?q=` | Venue IDs (name, city, Cricsheet venue ID when known), match counts |
| `GET /coverage` | Dataset coverage per format, limitations and attribution |

```http
GET /api/v1/matches?format=odi&team=13&season=2023/24&page_size=10
GET /api/v1/matches/1384429
→ {"id": "1384429", "result": "Bangladesh won by 3 wickets", "innings": [
    {"batting_team": {"name": "Sri Lanka"}, "total": 279, "wickets": 10, "overs": "49.3", …},
    {"batting_team": {"name": "Bangladesh"}, "total": 282, "wickets": 7, "overs": "41.1", …}]}
```

### Accounts

Design, cookie/CSRF details and limitations: [security.md](security.md). Sessions use two
`HttpOnly` cookies set by the API (`ci_access`, `ci_refresh`); browsers must send requests with
credentials (`fetch(..., {credentials: "include"})`). Every **unsafe** request (`POST`, `PUT`,
`PATCH`, `DELETE`) that uses a session must include the header `X-CSRF-Token: <csrf_token>` from
the latest session response, and if it carries an `Origin` header that origin must be the API's
own or listed in `CORS_ORIGINS`. Request bodies reject unknown fields (422).

| Endpoint | Purpose | Success |
|---|---|---|
| `POST /auth/register` | Body `{email, password, display_name?}`; creates the account and logs in | 201 `SessionResponse` |
| `POST /auth/login` | Body `{email, password}` | 200 `SessionResponse` |
| `GET /auth/session` | Current user (needs a valid access cookie) | 200 `SessionResponse` |
| `POST /auth/refresh` | Rotates both cookies using the refresh cookie (no CSRF header; Origin-checked) | 200 `SessionResponse` |
| `POST /auth/logout` | Ends this session, clears cookies (CSRF required) | 204 |
| `POST /auth/logout-all` | Ends every session of the user | 204 |
| `GET /me/favorites` | Favourite players with formats, matches and last match date in the imported data | 200 |
| `PUT /me/favorites/{player_id}` | Add (idempotent) | 201 created / 200 already a favourite |
| `DELETE /me/favorites/{player_id}` | Remove (idempotent) | 204 |
| `GET /me/comparisons` | Saved comparisons, newest update first (`page`, `page_size`) | 200 |
| `POST /me/comparisons` | Save a configuration (max 200 per user) | 201 |
| `GET /me/comparisons/{id}` | One saved configuration | 200 |
| `PATCH /me/comparisons/{id}` | Change title or any filter (same validation as POST) | 200 |
| `DELETE /me/comparisons/{id}` | Delete | 204 |
| `GET /me/comparisons/{id}/result` | `{saved, result}`; `result` is recomputed now and identical to `GET /compare` with the same parameters | 200 |
| `POST /auth/password-reset/request` | Body `{email}`. Emails a single-use reset link if the address has an account; **the same answer either way** (Origin-checked, no session) | 202 `{message}` |
| `POST /auth/password-reset/confirm` | Body `{token, password}`; sets the password, ends every session of the account and clears cookies | 204 |
| `POST /me/password` | Body `{current_password, new_password}` (CSRF). Other sessions end; this one stays signed in | 200 `{other_sessions_ended}` |
| `POST /me/delete-account` | Body `{password, confirm: "DELETE"}` (CSRF). Deletes the account, its favourites, saved comparisons, sessions and reset links in one transaction; clears cookies | 204 |

`SessionResponse` is `{user: {id, email, display_name, created_at}, csrf_token,
access_expires_at, session_expires_at}`; password hashes and tokens are never returned.
A saved comparison body uses the same shared filters as `/compare`:

```json
{"title": "Openers 2024", "player_a": "ba607b88", "player_b": "a343262c", "format": "odi",
 "from": "2024-01-01", "to": null, "opponent": null, "venue": null, "innings": null, "phase": null}
```

Errors: login failures are always 401 `invalid_credentials` ("Invalid email or password.");
registering an existing email is 409 `email_taken`; another user's comparison is 404
`comparison_not_found`; unknown players are 404 `player_not_found`; the same player twice is 422
`same_player`; `phase` with `format=test` is 422 `phase_not_available`; a 201st saved comparison
is 409 `limit_reached`; a missing/expired/revoked session is 401 (refresh once, then log in).

Account management errors: a reset request when email delivery is not configured is 503
`email_unavailable`; too many reset requests from one IP is 429 (too many for one address are
ignored silently, so the response cannot reveal which addresses exist); an unknown, expired,
superseded or already-used reset link is 400 `invalid_reset_token` (repeated failures from one
IP: 429); a wrong current password is **403** `incorrect_password` (not 401, so the client does
not end the session; 5 failures per account per 15 minutes: 429); a weak or unchanged new
password is 422 `weak_password` with `details`; `confirm` other than `"DELETE"` is 422
`validation_error`. Reset tokens never appear in responses or logs.

### Meta and health

`GET /coverage` returns `coverage` with `dataset` (per format: matches, `first_match_date`,
`last_match_date` — the dates actually available), `requested_from` (the international import target date,
which can be earlier than any available match; IPL-only imports do not change it) and `notes`.

`GET /api/v1` returns the API version and `data_source` (Cricsheet attribution); `GET /health`
and `GET /health/ready` are unchanged from Phase 2.

## Performance

Measured on the local 2000+ database (7,118 matches, 3.9 M deliveries, 900 MB; PostgreSQL 18 with
the default 128 MB `shared_buffers`, Windows laptop under memory pressure), warm, median of three,
2026-10-17:

| Request | Time |
|---|---|
| search, profile, match list (100 rows), coverage | 0.01–0.06 s |
| `/similar` (any format; largest pool 1,211 T20I batters) | 0.03–0.19 s |
| `/matches` history page (20 items), `/form` | 0.2–0.4 s |
| any player with a date range of a few seasons (e.g. Kohli ODIs 2008–09) | ~0.2 s |
| `/stats?format=test` for the longest Test career (Root, 169 Tests) | ~2.3 s |
| `/stats?format=odi` for Kohli (314 ODIs) | ~2.5 s |
| `/compare` Root v Kohli (Tests, no date filter) | ~3.6 s |
| `/matchups` (Kohli v Anderson Tests, Root v Ashwin Tests, Kohli v Bumrah IPL, …; 2026-10-31) | 0.1–0.5 s |
| `/stats` all three formats for Root | ~5.2 s |

The 2023+ database answered the heaviest requests in 0.5–1.3 s. With full careers a player can
need 30,000–60,000 deliveries per request (balls faced, at the non-striker's end, overs bowled,
fielding). Phase 8 changed the delivery lookup to use the per-player indexes first (it previously
scanned every delivery of every innings in scope; Root's Test stats took 5.3 s and the comparison
9.9 s before the change; results are identical). The remaining cost is reading and processing
those scattered deliveries per request; pre-aggregated per-innings tables would remove it and are
a candidate for a later phase. A larger `shared_buffers` also helps on machines with spare memory.

Every endpoint issues a fixed, small number of queries regardless of page size or innings count
(tested). Player search scans the 26.5k-row alias table (~20 ms); listing and match lookups use
existing indexes (< 1 ms). No caching was added because these timings do not need it.

## Testing locally

```bash
cd backend
python -m pytest tests/test_api_stats.py   # API against real fixtures in TEST_DATABASE_URL
python -m pytest tests/test_api_params.py  # validation and error behaviour (no database)
python -m pytest tests/test_auth_db.py     # accounts, sessions, favourites, saved comparisons
python -m uvicorn app.main:create_app --factory --reload   # then open http://localhost:8000/docs
```
