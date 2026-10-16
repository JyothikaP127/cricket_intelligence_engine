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
| People register | `https://cricsheet.org/register/people.csv` | 18,651 people | 1.2 MB |
| Name variants | `https://cricsheet.org/register/names.csv` | 7,551 variants | 0.16 MB |

Each archive contains one `<match id>.json` per match plus `README.txt` (an index line per match:
start date, team type, match type, gender, ID, teams; and the number of withheld matches) and
`LICENSE.txt` (the ODC-BY licence text). Cricsheet publishes **one archive per format covering all
years** — there are no per-year archives — so the whole archive is downloaded and the date range
is applied when validating/importing.

Out of scope: women's matches, non-official T20 internationals (`it20s_male_json.zip`), and all
domestic/franchise (club) cricket.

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

## 3. Format identification

The format comes from `info.match_type` **together with** `info.team_type` and `info.gender`
(`backend/app/ingest/formats.py`):

| Our format | Rule |
|---|---|
| `TEST` | `match_type == "Test"`, `team_type == "international"`, `gender == "male"` |
| `ODI` | `match_type == "ODI"`, `team_type == "international"`, `gender == "male"` |
| `T20I` | `match_type == "T20"`, `team_type == "international"`, `gender == "male"` |

- Official T20 internationals use `match_type: "T20"`, **not** `"IT20"`; `IT20` marks
  non-official internationals and is excluded. Club T20 matches also say `"T20"` but have
  `team_type: "club"` and are excluded. Women's matches are excluded.
- All 7,119 matches in the three archives satisfy these rules (verified 2026-10-16); the importer
  still classifies every match from its own JSON and reports exclusions.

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

1. **Not all historical international cricket.** Cricsheet men's data starts around **2001**;
   careers that began earlier are only partly covered, so totals differ from official records.
   Every statistic must state the matches and date range it is based on.
2. **Withheld Afghanistan matches.** Since 14 November 2024 Cricsheet withholds matches involving
   Afghanistan's men's team or played in the Afghanistan Premier League (archive READMEs on
   2026-10-16: 14 Tests, 159 ODIs, 163 T20Is). Afghanistan players' records, and opponents'
   records against Afghanistan, are incomplete. The UI must say so.
3. **Selected date range only.** Local development imports matches whose **start date** is on or
   after **2023-01-01** (`IMPORT_FROM_DATE`). The current local database holds 2,627 matches:
   143 Tests (2023-01-02 → 2026-10-09), 481 ODIs (2023-01-09 → 2026-10-13) and 2,003 T20Is
   (2023-01-03 → 2026-10-14), with 941,697 deliveries. A wider range can be imported later (§7).
4. **Optional metadata gaps** in the 2023+ data (see the report for current numbers):
   player of the match missing for 17 ODIs and 152 T20Is; umpires missing for 185 T20Is; city
   missing for 3 T20Is; venue registry IDs present only for matches in 1.3.0 files.
5. **No session, ball-tracking, fielding-position or shot data.** Test "phases" by session are
   not available.
6. **Unknown enum values** (new match types, dismissal kinds, methods) are accepted where they
   do not affect storage and are flagged for review.

## 7. Pipeline commands

All commands run from `backend/` with the virtual environment active and `DATABASE_URL` set
(only `import` and `report` need the database). See README "Data ingestion" for the full guide.

```bash
python -m app.ingest download                      # missing/invalid files only
python -m app.ingest download --update             # conditional re-download if Cricsheet changed
python -m app.ingest download --force              # always re-download
python -m app.ingest validate                      # 2023-01-01 onward, no database needed
python -m app.ingest import                        # 2023-01-01 onward (idempotent)
python -m app.ingest import --formats test,odi --from 2019-01-01 --to 2022-12-31
python -m app.ingest import --all-dates            # full available history
python -m app.ingest report [--run-id N]           # regenerate a data-quality report
```

The date rule is: a match is selected when its **start date** (`info.dates[0]`) is inside the
inclusive range, so a Test starting 2022-12-31 and ending in 2023 is not in a 2023+ import.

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
