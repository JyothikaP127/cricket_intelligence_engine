# Cricsheet test fixtures

These files are a **small extract of real Cricsheet data**, used only by the automated tests.

- **Source:** [Cricsheet](https://cricsheet.org) — `tests_male_json.zip`, `odis_male_json.zip`,
  `t20s_male_json.zip`, `register/people.csv` and `register/names.csv`, downloaded 2026-10-16;
  `ipl_male_json.zip` downloaded 2026-10-18.
- **Licence:** Open Data Commons Attribution License 1.0 (ODC-BY),
  <http://opendatacommons.org/licenses/by/1.0/>. The licence text distributed inside the Cricsheet
  archives is kept unchanged in [`LICENSE.txt`](LICENSE.txt).
- **Attribution:** Ball-by-ball data from Cricsheet (https://cricsheet.org), licensed under
  ODC-BY 1.0.

## Changes made to the original data

- `matches/<archive>/<id>.json` (15 matches, ingestion tests) and
  `matches_extra/<archive>/<id>.json` (6 matches, statistics tests): complete matches copied
  verbatim except that JSON whitespace was removed (re-serialised without indentation). No values
  were added, removed or edited.
- `readme/<archive>.txt`: the original archive `README.txt` header paragraph plus only the index
  lines for the matches above.
- `register/people.csv`, `register/names.csv`: the original header plus only the rows for the
  people referenced by these matches (562 people, including 63 added for the IPL matches). Rows
  are unchanged.
- `matches/ipl_male_json/<id>.json` (3 IPL matches) and `readme/ipl_male_json.txt` follow the
  same rules (whitespace removed only; README header plus their index lines).

Tests that need invalid input (malformed JSON, unknown names, corrupt archives) derive it from
these files inside the test itself; those derived variants are never written to the database
used for development or production.

## Why these matches

| Match | Archive | Covers |
|---|---|---|
| 1387604 | Test | 2024 two-day Test (four innings), 2023+ date range, reviews |
| 352662 | Test | 2009 drawn Test (outside the default 2023+ range) |
| 1554409 | ODI | 2026 ODI with `data_version` 1.3.0 venue registry IDs |
| 932861 | ODI | 2016 no-result ODI |
| 1187669 | T20I | super over, tie with `eliminator` |
| 1283034 | T20I | `retired not out` (not in the documented dismissal list) |
| 1424761 | T20I | unnamed substitute fielder (`{"substitute": true}`) |
| 1535418 | T20I | two wickets on one delivery |
| 1298152 | T20I | penalty extras |
| 1400988 | T20I | player replacements |
| 1415706 | T20I | DRS reviews with `type` |
| 1349128 | T20I | `absent_hurt` |
| 1141835 | T20I | `non_boundary` runs |
| 1511998 | T20I | no officials listed |
| 1407719 | T20I | outcome `method: Awarded` |
| 335982 | IPL | the first IPL match (2008), season labelled "2007/08" |
| 1216547 | IPL | 2020 tie decided by a super over, season labelled "2020/21" |
| 1359475 | IPL | 2023 Impact Player substitutions (squads of 12) |

### Statistics edge cases (`matches_extra/`)

| Match | Archive | Covers |
|---|---|---|
| 1384429 | ODI | 2023 World Cup: Angelo Mathews `timed out`, recorded on a ball that also took a catch |
| 1486776 | ODI | 10 penalty runs credited to the second innings before it started |
| 1534056 | T20I | `retired out` and `stumped` on the same delivery |
| 1383068 | T20I | stumped off a wide |
| 1495657 | T20I | source discrepancy: deliveries give a 45-run win, `outcome.by.runs` says 46 |
| 1457218 | T20I | source discrepancy: first innings 166, `target.runs` says 169 |
