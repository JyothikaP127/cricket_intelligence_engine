# Data Sources, Coverage and Licensing

Status: **approved in Phase 1** (2026-10-16). Figures were checked against
the Cricsheet website and a sample of 49 real match files on that date; they
change as Cricsheet adds matches.

## 1. Source: Cricsheet

- Downloads: <https://cricsheet.org/downloads/>
- JSON format: <https://cricsheet.org/format/json/>
- People/venue register: <https://cricsheet.org/register/>
- Licensing: <https://cricsheet.org/licensing/>

Cricsheet provides free ball-by-ball data for international and major
domestic cricket in JSON (and YAML/CSV/XML).

### Datasets in scope

| Format | Archive | Men's matches* | Zipped size* |
|---|---|---|---|
| Test | `downloads/tests_male_json.zip` | 896 | 16.1 MB |
| ODI | `downloads/odis_male_json.zip` | 2,596 | 16.8 MB |
| T20 International | `downloads/t20s_male_json.zip` | 3,627 | 13.8 MB |
| People register | `register/people.csv` | 18,651 people | 1.2 MB |
| Name variants | `register/names.csv` | 8,818 variants | 0.16 MB |

\* As of 2026-10-16.

Out of scope for now: women's matches, non-official T20 internationals
(`it20s_male_json.zip`), and all domestic/franchise (club) cricket.

Incremental updates: `downloads/recently_added_7_male_json.zip` (all men's
match types, so the importer must filter it).

## 2. Licence and attribution

- Match data and registers: **Open Data Commons Attribution License 1.0
  (ODC-BY)** — <http://opendatacommons.org/licenses/by/1.0/>.
- Public use **must attribute Cricsheet**. Redistributed data must state the
  licence and keep the original notices.
- The XML data alone is CC BY 4.0 (not used by this project).

Our obligations:
1. Site footer and README credit: "Ball-by-ball data from
   [Cricsheet](https://cricsheet.org), licensed under ODC-BY 1.0."
2. Do not commit the raw archives to Git (size, not licence, is the reason;
   they are gitignored under `data/raw/`).
3. Small real match files used as test fixtures keep their `meta` block intact.

## 3. Format identification (important)

The format is determined by `info.match_type` **together with**
`info.team_type` and `info.gender`:

| Our format | Rule |
|---|---|
| Test | `match_type == "Test"` and `team_type == "international"` and `gender == "male"` |
| ODI | `match_type == "ODI"` and `team_type == "international"` and `gender == "male"` |
| T20I | `match_type == "T20"` and `team_type == "international"` and `gender == "male"` |

- Official T20 internationals use `match_type: "T20"`, **not** `"IT20"`.
  `IT20` marks *non-official* international T20s and is excluded.
- Domestic T20 matches also use `"T20"` but have `team_type: "club"`; they
  are excluded and must never be merged into T20I statistics.
- `ODM` / `MDM` (club one-day / multi-day) are excluded.

Verified on the 49-file sample: 35 × (`T20`, international), 7 × `ODI`,
1 × `Test`, 3 × `ODM` club, 3 × `MDM` club.

## 4. JSON schema map (data_version 1.3.0)

Top level: `meta` (`data_version`, `created`, `revision`), `info`, `innings[]`.
The Cricsheet match ID is the file name (e.g. `1529231.json`).

| Need | Source fields | Notes |
|---|---|---|
| Match date(s) | `info.dates[]` | Always an array; Tests span several days |
| Format | `info.match_type`, `team_type`, `gender` | See §3 |
| Format sequence | `info.match_type_number` | Optional (e.g. T20I #4180) |
| Series/event | `info.event{name, match_number, group, stage}` | Optional |
| Season | `info.season` | `"2024"` or `"2023/24"` |
| Overs limit | `info.overs`, `info.balls_per_over` | `overs` absent for Tests |
| Teams | `info.teams[]` | Exactly two names |
| Squads/XIs | `info.players{team: [names]}` | Names, resolved via registry |
| Player IDs | `info.registry.people{name: id}` | 8-hex stable ID — our primary key |
| Venue | `info.venue`, `info.city`, `info.registry.venues` | Venue IDs since 1.3.0; city optional |
| Toss | `info.toss{winner, decision, uncontested?}` | |
| Result | `info.outcome{winner, by{runs/wickets/innings}, result, method, eliminator, bowl_out}` | `result` ∈ draw / tie / no result; `method` e.g. D/L |
| Player of match | `info.player_of_match[]` | Optional |
| Innings | `innings[].team`, `declared`, `forfeited`, `super_over`, `target{runs, overs}`, `penalty_runs{pre, post}`, `powerplays[]`, `absent_hurt[]` | `overs` absent if forfeited |
| Delivery | `overs[].over` (0-based), `deliveries[]` | |
| Batter / bowler | `batter`, `bowler`, `non_striker` | Names (resolve with registry) |
| Runs | `runs{batter, extras, total, non_boundary?}` | `non_boundary` marks e.g. 4 all-run |
| Extras | `extras{wides, noballs, byes, legbyes, penalty}` | Only types that occurred appear |
| Wickets | `wickets[]{kind, player_out, fielders[{name}]}` | Can be >1 per ball; player_out may be the non-striker |
| Substitutes | `replacements{match[], role[]}` | Concussion subs, etc. |
| DRS | `review{by, batter, decision, umpire, umpires_call}` | Optional |

Documented wicket kinds: bowled, caught, caught and bowled, lbw, stumped,
run out, retired hurt, hit wicket, obstructing the field, hit the ball twice,
handled the ball, timed out. **The sample also contains `retired out`, which
is not in the documented list** — the parser must accept unknown kinds and
report them rather than fail or drop them.

## 5. Coverage and limitations

1. **Start date.** Men's data begins around **2001**. Careers that began
   earlier are partially covered, so totals will differ from official career
   records. The UI must show "based on N covered matches, YYYY–YYYY".
2. **Withheld Afghanistan matches.** Cricsheet withholds matches involving
   Afghanistan (as of 2026-10-16: 14 Tests, 159 ODIs, 163 T20Is across
   genders). Afghanistan players' records, and opponents' records against
   Afghanistan, are therefore incomplete. The UI must warn about this.
3. **Optional fields can be missing**: `player_of_match`, `match_type_number`,
   `city`, `event`, `powerplays`, umpires, reviews. Missing values are stored
   as `NULL` and shown as "not available" — never as 0.
4. **Matches without play**: abandoned/no-result matches may have zero
   innings. They are stored (for results) but contribute no ball-by-ball stats.
5. **Names are short and not unique** (e.g. "V Kohli"). Full names are not in
   the data. See [statistics-definitions.md](statistics-definitions.md) §1.
6. **No sessions/fielding positions/ball tracking.** Test "phases" by session,
   pitch maps, and shot types are not available.
7. **Unknown enum values** (new `match_type`, `gender`, `kind`, `method`
   values) are possible; the importer logs them for review.

## 6. Import strategy

1. Download archives + register into `data/raw/` (gitignored). Record each
   archive's download date and checksum.
2. Parse each match file; validate required fields and the format rule (§3).
3. Upsert by Cricsheet match ID (idempotent: re-running changes nothing),
   storing `data_version`, `revision`, and source file name.
4. Players and venues are upserted by registry ID; names from the register.
5. Rebuild derived per-player-per-match batting/bowling/fielding tables.
6. Emit a data-quality report: counts per format, skipped files and reasons,
   unknown enum values, matches without innings.

**Local development subset:** men's Test, ODI and T20I matches with
`dates[0] >= 2023-01-01` (`IMPORT_FROM_DATE`, roughly 800 matches). The full
import is the same command without the date filter.

**Size estimate for the full dataset:** ~4.2 million deliveries; roughly
0.4–0.8 GB in PostgreSQL including indexes (to be measured after the first
import). See [deployment.md](deployment.md) for the free-tier implications.
