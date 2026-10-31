# Data Sources, Coverage and Licensing

Status: **implemented in Phase 3** (2026-10-16). Facts below were verified against the Cricsheet
website and the downloaded files on that date; counts change as Cricsheet adds matches.

## 1. Source: Cricsheet

- Downloads: <https://cricsheet.org/downloads/>
- JSON format: <https://cricsheet.org/format/json/>
- People/venue register: <https://cricsheet.org/register/>
- Licensing: <https://cricsheet.org/licensing/>
- Withheld matches: <https://cricsheet.org/article/explanation-for-withholding-of-afghanistani-matches>

### Files used

| Purpose | URL | Matches / rows (2026-10-16) | Size |
|---|---|---|---|
| Men's Tests | `https://cricsheet.org/downloads/tests_male_json.zip` | 896 | 16.9 MB |
| Men's ODIs | `https://cricsheet.org/downloads/odis_male_json.zip` | 2,596 | 17.6 MB |
| Men's T20Is | `https://cricsheet.org/downloads/t20s_male_json.zip` | 3,627 | 14.5 MB |
| Indian Premier League (men) | `https://cricsheet.org/downloads/ipl_male_json.zip` | 1,243 (2026-10-18) | 5.2 MB |
| People register | `https://cricsheet.org/register/people.csv` | 18,651 people | 1.2 MB |
| Name variants | `https://cricsheet.org/register/names.csv` | 7,551 variants | 0.16 MB |

Each archive contains one `<match id>.json` per match plus `README.txt` (an index line per match:
start date, team type, match type, gender, ID, teams; and the number of withheld matches) and
`LICENSE.txt` (the ODC-BY licence text). Cricsheet publishes **one archive per format covering all
years** — there are no per-year archives — so the whole archive is downloaded and the date range
is applied when validating/importing.

The IPL archive (downloaded 2026-10-18; Last-Modified 2026-10-07; SHA-256
`6fe9142db9e139e4f77a5634ddc61c1c72a26a56bee2fe5affe5921867de04b3`, recorded in
`data/raw/cricsheet/manifest.json`) has the same layout and its own `LICENSE.txt` (ODC-By). Its
README lists 1,243 matches and reports no withheld matches.

Out of scope: women's matches, non-official T20 internationals (`it20s_male_json.zip`), and all
domestic/franchise (club) cricket **except the IPL**.

## 2. Licence and attribution

- Match data and both registers: **Open Data Commons Attribution License 1.0 (ODC-BY)** —
  <http://opendatacommons.org/licenses/by/1.0/>. (Only Cricsheet's XML data is CC BY 4.0; it is
  not used.)
- ODC-BY requires that **any public use of the data, or works produced from it, attributes
  Cricsheet**, that the licence is made clear, and that notices on the original data are kept.

How this project complies:
1. The attribution text lives in one place, `backend/app/ingest/sources.py` (`ATTRIBUTION`), and
   is returned by `GET /api/v1` as `data_source` so the website can display it (footer, about
   page) together with the licence link. The CLI prints it after every import and every
   data-quality report includes it.
2. README credit: "Ball-by-ball data from Cricsheet (https://cricsheet.org), licensed under the
   Open Data Commons Attribution License 1.0."
3. Raw archives are not committed (size; they are gitignored under `data/raw/`). The small test
   extract in `backend/tests/fixtures/cricsheet/` keeps Cricsheet's `LICENSE.txt` unchanged and a
   README describing exactly what was extracted and how it was changed (whitespace only).
4. IPL data comes from the same Cricsheet downloads under the same ODC-BY licence, so the same
   attribution covers it; the website footer and Coverage page say "International and IPL
   ball-by-ball data from Cricsheet". Cricsheet's licence page places no restriction on specific
   competitions. "Indian Premier League", "IPL" and the franchise names are trademarks of their
   owners: they are used only to describe the data, no logos are shown, and the Coverage page
   states that the site is not affiliated with the BCCI, the IPL or any franchise.

## 3. Format identification

The format comes from `info.match_type` **together with** `info.team_type` and `info.gender`
(`backend/app/ingest/formats.py`):

| Our format | Rule |
|---|---|
| `TEST` | `match_type == "Test"`, `team_type == "international"`, `gender == "male"` |
| `ODI` | `match_type == "ODI"`, `team_type == "international"`, `gender == "male"` |
| `T20I` | `match_type == "T20"`, `team_type == "international"`, `gender == "male"` |
| `IPL` | `match_type == "T20"`, `team_type == "club"`, `gender == "male"`, `info.event.name == "Indian Premier League"` (exact) |

- Official T20 internationals use `match_type: "T20"`, **not** `"IT20"`; `IT20` marks
  non-official internationals and is excluded. Club T20 matches also say `"T20"` but have
  `team_type: "club"` and are excluded. Women's matches are excluded.
- All 7,119 matches in the three archives satisfy these rules (verified 2026-10-16); the importer
  still classifies every match from its own JSON and reports exclusions.
- The IPL is the only club competition imported. Any other club match (or a club match whose
  event is not exactly "Indian Premier League") is excluded with reason `team_type_club`. All
  1,243 matches in the IPL archive are men's club T20 matches of that event (all `overs: 20`,
  `balls_per_over: 6`; `data_version` 1.2.0).
- **IPL is a separate format.** It is never part of "all formats": combined totals, unfiltered
  per-format statistics, unfiltered match history and the unfiltered matches list cover Test, ODI
  and T20I only. IPL appears only when `format=ipl` is chosen.

## 4. JSON schema as found in the data

Two data versions are present: `1.2.0` (7,027 files) and `1.3.0` (92 files; adds venue IDs in
`info.registry.venues`). Observations from profiling all 7,119 files that differ from, or are not
spelled out in, the published format description:

| Observation | Handling |
|---|---|
| Venue IDs exist only in 1.3.0 files | `venues` keyed by (name, city); `cricsheet_id` stored when present |
| Dismissal kinds `retired out` (23) and `retired not out` (7) are not in the documented list | Stored as given; flagged `undocumented_wicket_kind` |
| Fielders `{"substitute": true}` with no name (15) | Stored with `person_id` NULL, `is_substitute` true |
| `event.group` is a string or an integer | Stored as text |
| `miscounted_overs[...].balls` is a string or an integer; keys are 0-based over numbers | Stored verbatim (JSONB); used to excuse 5/7-ball overs |
| `review.type` and `review.umpires_call` present on some reviews; `umpire` sometimes absent | Optional columns |
| `actual_delivery` (e.g. `"2.3"`) on every delivery; a no-ball and the following legal ball share the label | Stored as `ball_label`; ordering uses source position |
| `runs.non_boundary` only ever appears as `true` | NULL when absent |
| Two wickets on one delivery (8), e.g. a caught plus a `timed out` | All wickets stored in order; flagged |
| No unmapped names; no registry IDs missing from `people.csv` | Still validated on every import |
| README index start dates match `info.dates[0]` for all matches | Used to skip out-of-range files; JSON date re-checked |

Field mapping (source → table.column):

| Source | Stored in |
|---|---|
| file name | `matches.source_match_id` |
| `meta.data_version`, `created`, `revision` | `matches.data_version`, `source_created`, `source_revision` (+ `content_sha256`) |
| `info.match_type`, `gender`, `team_type`, `match_type_number` | `matches.*` (+ derived `format`) |
| `info.dates[]`, `season` | `matches.dates`, `start_date`, `end_date`, `season` |
| `info.event{name, sub_name, match_number, group, stage}` | `matches.event_*` |
| `info.venue`, `city`, `registry.venues` | `matches.venue_name`, `city`, `venue_id` → `venues` |
| `info.teams[]` | `matches.team1_id`, `team2_id` → `teams` |
| `info.toss{winner, decision, uncontested}` | `matches.toss_*` |
| `info.outcome{winner, by{runs,wickets,innings}, result, method, eliminator, bowl_out}` | `matches.outcome_*` |
| `info.players{team: [...]}` | `match_players` (squad order kept) |
| `info.officials{...}` | `match_officials` (role, position, person) |
| `info.player_of_match[]` | `match_awards` |
| `info.registry.people` | `people` (+ `person_aliases` source `match`) |
| `info.missing`, `supersubs`, `bowl_out` | `matches.source_missing`, `source_extra` (JSONB, verbatim) |
| `innings[]` | `innings` (`innings_number` = position, `is_super_over`, `declared`, `forfeited`, `target_*`, `penalty_runs_*`, `miscounted_overs`) |
| `innings[].powerplays`, `absent_hurt` | `innings_powerplays`, `innings_absent_hurt` |
| `overs[].deliveries[]` | `deliveries` (`sequence`, `over_number`, `ball_in_over`, `ball_label`, batter/bowler/non-striker IDs, `runs_*`, extras columns) |
| `wickets[]`, `fielders[]` | `wickets`, `wicket_fielders` |
| `review`, `replacements` | `delivery_reviews`, `delivery_replacements` |
| `people.csv` | `people` (`name`, `unique_name`), `person_identifiers` (`key_*` columns), `person_aliases` |
| `names.csv` | `person_aliases` (source `names_csv`) |

## 5. Missing data versus zero

- An optional field the source does not supply is stored as **NULL** and must be shown as
  "not available" — never 0, false or an empty string. Examples: `city`, `overs_limit` (Tests),
  `match_type_number`, outcome margins, `toss_uncontested`, `target_*`, `penalty_runs_*`,
  `ball_label`, review umpire.
- Three cases are genuine zeros/falses because the **source format defines absence that way**:
  - extras types (`wides`, `noballs`, `byes`, `legbyes`, `penalty`): the source lists only the
    types that occurred, and the importer checks that their sum equals `runs.extras`;
  - innings flags `declared`, `forfeited`, `super_over`: written only when true;
  - `is_substitute` on fielders: written only when true.
- A missing list (e.g. no officials, no player of the match) is stored as **no rows**, and the
  data-quality report counts such matches.

## 6. Coverage and limitations

1. **Not all historical international cricket.** Imports request matches from **2000-01-01**,
   but Cricsheet's men's archives start later: the earliest match is **2001-12-19** (Test),
   **2002-06-27** (ODI) and **2005-02-17** (T20I) — Cricsheet's coverage page lists "earliest
   provided" as Dec 2001, Jun 2002 and Feb 2005. Later years are not complete either (e.g. only
   3 ODIs from 2002 and 1 Test from 2001; some matches have no data file). Careers that began
   earlier are only partly covered, so totals differ from official records. Every statistic must
   state the matches and date range it is based on; the API reports the requested target
   (`coverage.requested_from`, set by the international imports) separately from the actual dates
   per format.
2. **Withheld Afghanistan matches.** Since 14 November 2024 Cricsheet withholds matches involving
   Afghanistan's men's team or played in the Afghanistan Premier League (archive READMEs on
   2026-10-16: 14 Tests, 159 ODIs, 163 T20Is). Afghanistan players' records, and opponents'
   records against Afghanistan, are incomplete. The UI must say so.
3. **Imported range.** Matches whose **start date** is on or after **2000-01-01**
   (`IMPORT_FROM_DATE`; before Phase 8 the default was 2023-01-01). The local database
   (import runs #4–#5, 2026-10-17) holds **7,118 matches** and **3,917,947 deliveries**:

   | Format | Matches | First match | Last match | Deliveries |
   |---|---|---|---|---|
   | Test | 896 | 2001-12-19 | 2026-10-09 | 1,724,856 |
   | ODI | 2,596 | 2002-06-27 | 2026-10-13 | 1,377,050 |
   | T20I | 3,626 | 2005-02-17 | 2026-10-14 | 816,041 |

   That is every match in the three archives except one rejected T20I (§8). 5,502 different
   players appear in match squads (18,651 people in the register).
4. **Optional metadata gaps** (matches with no value, from the import report): city missing for
   98 Tests, 281 ODIs, 123 T20Is; player of the match missing for 10 Tests, 147 ODIs, 316 T20Is;
   umpires missing for 254 T20Is; event name missing for 8 Tests, 14 ODIs, 62 T20Is; venue
   registry IDs are present only in newer (1.3.0) files.
5. **No session, ball-tracking, fielding-position or shot data.** Test "phases" by session are
   not available.
6. **IPL** (import run #6, 2026-10-18, local): all **1,243** matches from the first season
   (2008-04-18) to 2026-05-31, **295,732** deliveries, 0 rejected; 6 warnings, all the
   `retired out` dismissal kind (handled as out, not credited to the bowler). 809 players appear
   in IPL squads; 19 franchise names are stored.
   - **Season labels.** Cricsheet labels three seasons "2007/08" (the 2008 IPL), "2009/10"
     (2010) and "2020/21" (2020); every other season is a single year, and every season's
     matches fall within one calendar year. The raw label is stored unchanged; the API and
     website name each IPL season by the year it was played, and the `season` filter selects
     matches with start dates in that year.
   - **Franchise names as recorded.** Renamed franchises are not merged: Delhi Daredevils (161
     appearances) / Delhi Capitals (120), Kings XI Punjab (190) / Punjab Kings (88), Royal
     Challengers Bangalore (240) / Royal Challengers Bengaluru (46), and Rising Pune
     Supergiants (14) / Rising Pune Supergiant (16). Defunct franchises (Deccan Chargers, Kochi
     Tuskers Kerala, Pune Warriors, Gujarat Lions) keep their own names.
   - **Impact Player (2023 onwards).** 557 `impact_player` replacements are stored. Cricsheet
     lists both the incoming and the replaced player in the team's squad (12 per side; 13 with a
     concussion substitute), so both are credited with the match, consistent with official
     records. Six `concussion_substitute` replacements are stored the same way.
   - **Identities.** Players are keyed by the registry ID in each match file, so a player in both
     IPL and international cricket has one ID. `python scripts/check_ipl_identities.py` (read-only)
     checks that every IPL squad member is in the register (809 of 809), that no ESPNcricinfo ID
     is shared by two people (0), and lists the 16 scorecard names used by several players (e.g.
     three "Rashid Khan"s), which stay separate by ID. 505 IPL players also have international
     matches; 304 are IPL-only.
   - Local database growth from the IPL import: **+70.2 MB** (900 → 970 MB), of which deliveries
     +62.0 MB, match squads +3.0 MB, wickets +1.8 MB.
   - **Production** (also import run #6 there, 2026-10-18). The results matched the local
     import: 1,243 inserted, 0 rejected, 295,732 deliveries and the same 6 warnings.
     International counts were unchanged, and the database grew by 78 MB (881 → 959 MB).
     Reconciliation and the identity checks passed, and `compare_databases.py` reports
     identical cricket data. IPL-only imports do not change `coverage.requested_from`, the
     international import target.
7. **Unknown enum values** (new match types, dismissal kinds, methods) are accepted where they
   do not affect storage and are flagged for review.

## 7. Pipeline commands

All commands run from `backend/` with the virtual environment active and `DATABASE_URL` set
(only `import` and `report` need the database). See README "Data ingestion" for the full guide.

```bash
python -m app.ingest download                      # missing/invalid files only
python -m app.ingest download --update             # conditional re-download if Cricsheet changed
python -m app.ingest download --force              # always re-download
python -m app.ingest validate --from 2000-01-01    # no database needed
python -m app.ingest import --from 2000-01-01      # idempotent; rerun to resume after any stop
python -m app.ingest import --formats test,odi --from 2019-01-01 --to 2022-12-31
python -m app.ingest import --all-dates            # full available history
python -m app.ingest download --formats ipl        # the IPL archive only
python -m app.ingest import --formats ipl --all-dates   # IPL: every season from 2008
python -m app.ingest report [--run-id N]           # regenerate a data-quality report
```

The date rule is: a match is selected when its **start date** (`info.dates[0]`) is inside the
inclusive range, so a Test starting 2022-12-31 and ending in 2023 is not in a 2023+ import.
No match in the current archives starts before 2000-01-01, so `--from 2000-01-01` and
`--all-dates` select the same matches today.

## 7a. Automatic updates

`python -m app.ingest update` keeps an imported database current with the **same four official
archives and the register** (no other source). It is designed to run once a day from GitHub
Actions (`.github/workflows/cricsheet-update.yml`, disabled until enabled; see
[deployment.md](deployment.md#automatic-cricsheet-updates)) and can be run by hand.

| Step | What happens |
|---|---|
| Lock | A PostgreSQL advisory lock: a second run (schedule, manual, another machine) exits with code 3 and changes nothing |
| Check | One conditional `GET` per archive with the `Last-Modified`/`ETag` of the last **processed** version (stored in `data_update_runs.sources`). `304 Not Modified` = nothing downloaded. Network errors and 429/5xx are retried 3 times with backoff |
| Verify | A changed archive is size-limited, hashed (SHA-256), checked as a zip (CRC, member names, compression ratio) and must contain `README.txt` and an ODC-By `LICENSE.txt`; otherwise the run fails before touching the database. A changed archive with the same SHA-256 as the processed one counts as unchanged |
| Compare | Every match file in a changed archive is hashed and compared with `matches.content_sha256` (the hash of the same raw file stored at import). New IDs → candidates; same hash → skipped; different hash → **source change** (below) |
| Import | New matches go through the normal selection and validation (format rules, IPL event name, `IMPORT_FROM_DATE`, schema checks) and loader. The register, the matches, the `import_runs` record, **reconciliation of the new matches** and the **identity checks** (players in the register, no shared ESPNcricinfo IDs) run in **one transaction**: it is committed only if every internal reconciliation check passes and no identity is split. Rejected files are reported and skipped |
| Derived data | Statistics, matchups, coverage and match lists are computed from the stored deliveries on demand, so they include the new matches the moment the transaction commits (no separate cache). Similarity features are rebuilt for the formats that gained matches; if that fails the API reports them as stale until the next build |
| Record | `data_update_runs`: trigger, status, per-source URL, size, SHA-256, Last-Modified, matches new/changed/skipped/rejected, the import run, reconciliation and similarity results, warnings and errors |

**Idempotency.** Matches are keyed by Cricsheet ID and imported only when absent, deliveries are
unique per innings and sequence, and the whole import is one transaction, so repeated or
interrupted runs never duplicate matches, innings or deliveries. A run that was killed is marked
`abandoned` by the next run, which simply imports the same new matches again.

**Changed source files.** Cricsheet sometimes revises a match that is already imported. Such a
file is **never applied automatically**. The update loads the new version inside a transaction
that is always rolled back, compares what users can see (result, teams, toss, innings totals,
wickets, a hash of the ball-by-ball sequence, squads) with the stored match, and records a row in
`source_match_changes` (`material = true` if anything visible differs; metadata-only revisions,
e.g. `meta.revision`, are `false`). An administrator then decides:

```bash
python -m app.ingest changes list                 # pending changes with their differences
python -m app.ingest changes apply 12 --by "name" --note "checked against the scorecard"
python -m app.ingest changes dismiss 12 --by "name" --note "metadata only"
```

`apply` re-reads the archive, refuses if Cricsheet has moved on to yet another version, re-imports
that match in one transaction (same row ID, children replaced) and commits only if it still
reconciles; the decision, who made it and the import run are kept as the audit trail. A dismissed
version is never reported again; a newer version is reported as a new change.

First real run (local copy of the database, 2026-10-31): the four archives had changed since
2026-10-14/18; 8,361 imported match files were byte-identical to their stored hashes; 31 new
matches (11 ODI, 19 T20I, 1 Test, 2026-10-14 to 2026-10-25) were imported with 0 reconciliation
failures over 62 innings, 0 players outside the register and 0 shared ESPNcricinfo IDs; one file
was out of scope. The run took 3 min 46 s including similarity rebuilds; the next run received
`304 Not Modified` for every archive and took 9 s.

## 8. Data-quality report

Every `validate`/`import` writes `data/processed/quality_reports/<run>.json` and `.md` (plus
`latest.json` / `latest.md`). Sections:

- **Coverage and limitations** — the notes in §6 and the attribution.
- **Files** — each archive's status (validated / rejected / missing), match-file count, size,
  SHA-256 and download time (from `data/raw/cricsheet/manifest.json`), and the withheld counts
  stated in each archive README.
- **Matches** — discovered, outside the date range, selected, rejected, loaded
  (inserted / updated / unchanged), excluded by classification, duplicate IDs, and counts by
  format and start year.
- **Database contents** (import only) — matches, deliveries, distinct batters/bowlers and
  players by format; integrity checks; missing optional metadata; dismissal kinds.
- **Validation findings** — counts by severity and code, with examples.

How to read it:
- An **error** rejects a match — nothing is guessed or partially stored. Errors include
  unparseable JSON, missing required fields, names with no registry ID, and teams that are not
  in the match.
- A **warning** means the match was stored exactly as supplied but looks unusual (e.g. an over
  with seven legal balls not noted in `miscounted_overs`, batter runs above six, runs that do not
  add up, undocumented dismissal kinds, two wickets on one ball).
- Integrity checks named `duplicate_*` and `*_gaps` must be **0**. A non-zero value indicates a
  bug in the importer, not a data issue.
- Missing-metadata counts are counts of NULLs (unknown values), not zeros.

First 2023+ import (run #3, 2026-10-16): 2,627 matches selected, 0 rejected, 0 errors,
29 warnings (21 undocumented dismissal kinds, 7 balls with two wickets, 1 `timed out` dismissal of
a player who was not at the crease — all genuine source records). All integrity checks are 0.

Historical backfill (runs #4–#5, 2026-10-17; report `import_run_5.md`): 7,118 matches selected
from 7,119 archive files, 1 rejected, 0 load failures after the fix below. Run #4 was stopped
externally (host low on memory) after committing 2,884 matches and is recorded as `failed` with
an explanation; run #5 inserted the remaining 1,607 and found 5,511 unchanged. All integrity
checks are 0. Findings (all stored exactly as supplied unless rejected):

| Finding | Count | Notes |
|---|---|---|
| `player_in_both_teams` (error → rejected) | 1 | T20I **1229824** (Isle of Man v Guernsey, 2020-08-21): "J Butler" (`efcb778e`) is listed in both squads; one J Butler bats for Guernsey and one bowls for Isle of Man, including to "himself" on 8 balls (the 8 `same_player_two_roles` warnings). Almost certainly two people sharing one registry ID; it cannot be split without inventing an identity, so the match is not imported. **Unresolved.** |
| `undocumented_wicket_kind` | 30 | `retired not out` / `retired out`, handled per the Laws (statistics-definitions §3) |
| `overs_limit_above_format_standard` | 11 | T20Is whose `info.overs` is 50 although no innings goes past over 20 (e.g. 894293, 1213874–5, 1473145–7, 1448360/2, 1552895–7): a metadata error in the source; ball-by-ball data is a normal T20I |
| `batter_runs_above_six` | 8 | 7 or 8 runs off one ball (overthrows), genuine |
| `multiple_wickets_one_ball` | 8 | e.g. a run out plus another dismissal on one delivery |
| `player_out_not_at_crease` | 1 | ODI 1384429: Angelo Mathews *timed out* (correct) |
| `over_too_many_legal_balls` | 1 | an umpire's miscount not flagged in the source |

**Importer fix found by the backfill.** ODI 1185312 (South Africa v England, 2020-02-09) records a
review decision `"technical failure"` (17 characters), longer than the `VARCHAR(16)` column, so it
failed to load (rolled back on its own). Migration `0005` widens
`delivery_reviews.decision` to 32 characters; every other short text column was checked against
all 7,119 archive files and has room. The match now loads normally.

**Reconciliation** (`python -m app.services.stats.reconcile`, 2026-10-17, 186 s): all internal
checks pass for 7,118 matches and 15,729 innings. Two source discrepancies remain (both T20Is,
both already known, data not altered; see statistics-definitions §12).

## 9. Player photos

Photos are **not** Cricsheet data. They come from **Wikimedia Commons**, chosen through
**Wikidata**, and nothing is stored in the database. The script that builds them is
`backend/scripts/fetch_player_photos.py`. It writes `backend/app/data/player_photos.json`, which
holds URLs and attribution only, no image files. The API attaches the matching entry as `photo`.

How a photo is matched to a player, so that it can only be the right person:
1. Take the player's ESPNcricinfo ID from the Cricsheet register (`person_identifiers`). Only
   players with imported matches are included.
2. Find the Wikidata person (`P31 = Q5`) whose "ESPNcricinfo player ID" (`P2697`) is exactly
   that ID. If more than one item matches, the player is skipped.
3. Check that the Cricsheet surname appears in the item's English or multilingual label or
   aliases. This guards against a wrong ID on Wikidata; failures are skipped.
4. Use the item's image (`P18`), and keep it only if its Commons licence is free: CC BY, CC
   BY-SA, CC0, public domain, Public Domain Mark or GODL-India. GFDL-only files are skipped
   because GFDL requires attaching the full licence text.
5. Skip any image that Wikidata lists for more than one player: it is a team or action shot,
   not a portrait of one person.

Names are never used to pick a photo, and no photo is ever assigned by hand. Players without a
verified photo get a coloured initials avatar, and an image that fails to load falls back to
initials.

**Attribution:**
- Every player profile and comparison card shows the photo's author, licence (linked) and
  Commons file page.
- Search results and Similar Players show the same credit as a tooltip.
- The footer and the Coverage & About page explain the source.

Run on 2026-10-17 (5,501 players with an ESPNcricinfo ID):

| Outcome | Players |
|---|---|
| Photos found | 730 |
| No Wikidata item | 2,778 |
| No image on Wikidata | 1,965 |
| Skipped by the name check | 17 |
| Ambiguous ID | 3 |
| Licence not accepted (GFDL) | 2 |
| Image shared by several players (2026-10-18) | 6 |

To refresh, run `python scripts/fetch_player_photos.py` from `backend/` (it reads the local
database), review the skipped-player lines, commit the JSON and redeploy the backend.
Thumbnails are served by Wikimedia (`upload.wikimedia.org` / `thumb.wikimedia.org`). This is
free; Wikimedia's guidelines ask for a descriptive User-Agent, which the script sends.
