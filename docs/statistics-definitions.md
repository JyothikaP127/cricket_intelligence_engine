# Statistics Definitions

Status: **draft** (Phase 1; data availability updated in Phase 3). Each definition below will be implemented in
`backend/app/services/stats/` with unit tests built from real Cricsheet
deliveries. Changes to a definition must update this file and its tests.

## General rules

- Statistics are always **per format** (Test, ODI, T20I). There is no
  combined "all formats" figure unless the UI explicitly labels it.
- Statistics cover **only matches present in Cricsheet**; every view shows
  the number of matches and the date range covered.
- **Unavailable ≠ zero.** When a value cannot be computed (no data, or a
  division by zero) the API returns `null` with a reason, and the UI shows
  "—" or "not available".
- **Super overs are excluded** from batting and bowling records (they are
  stored, and can be shown separately).
- **Data available (Phase 3).** Every delivery is stored with batter, bowler,
  non-striker, `runs_batter`, `runs_extras`, `runs_total`, the extras breakdown
  (`wides`, `noballs`, `byes`, `legbyes`, `penalty`), wickets (kind, player out,
  fielders) and its innings' `is_super_over` flag, in source order. Extras
  columns are genuine zeros when the type did not occur (the importer checks
  they sum to `runs_extras`); every other optional value is NULL when the source
  does not supply it. See [data-sources.md §5](data-sources.md#5-missing-data-versus-zero).

## 1. Player identity

- A player is identified by the Cricsheet registry ID (`info.registry.people`),
  never by name. Two different players can share a name, and one player can
  appear under several names.
- Display name: `unique_name` from `register/people.csv`. Search also covers
  `names.csv` variants. Full names (e.g. "Virat Kohli" vs "V Kohli") are not
  in the data; an optional, documented alias table may be added later.
- A player's team is recorded **per match** (some players have represented
  two countries).

## 2. Matches and innings

- **Match played:** the player appears in `info.players` for that match.
  Replacements: a player who comes in via `replacements.match` (e.g.
  concussion substitute) is counted as playing that match. *(Rule to confirm
  in Phase 4.)*
- **Batting innings:** the player faced at least one ball or was dismissed
  (e.g. run out without facing). Players who did not bat are "DNB".

## 3. Batting

| Statistic | Definition |
|---|---|
| Runs | Sum of `runs.batter` on deliveries the player faced |
| Balls faced | Deliveries faced **excluding wides**; no-balls count as balls faced |
| Dismissals | Wickets where `player_out` is the player, **excluding `retired hurt` and `retired not out`** (both count as not out). `retired out` **is** a dismissal. (`retired out` and `retired not out` occur in the data but are not in Cricsheet's documented list; confirm in Phase 4.) |
| Not outs | Batting innings − dismissals |
| Average | Runs ÷ dismissals; `null` when dismissals = 0 |
| Strike rate | 100 × runs ÷ balls faced; `null` when balls = 0 |
| 4s / 6s | `runs.batter` of 4 / 6 **where `non_boundary` is not true** |
| 50s / 100s | Innings scores 50–99 / ≥ 100 (a 100 is not also a 50) |
| Highest score | Maximum innings score, with `*` if not out |
| Dot-ball % | Balls faced with `runs.batter == 0` ÷ balls faced |

## 4. Bowling

| Statistic | Definition |
|---|---|
| Legal balls | Deliveries without `wides` or `noballs` |
| Overs | Legal balls shown as `overs.balls` (6-ball overs; use `balls_per_over`) |
| Runs conceded | `runs.batter` + wides + no-balls. **Byes, leg-byes and penalty runs are not charged** to the bowler |
| Wickets | Wickets of kind bowled, caught, caught and bowled, lbw, stumped, hit wicket. **Not** run out, retired hurt/out, obstructing the field, handled the ball, hit the ball twice, timed out |
| Average | Runs conceded ÷ wickets; `null` when wickets = 0 |
| Economy | Runs conceded ÷ (legal balls ÷ 6) |
| Strike rate | Legal balls ÷ wickets; `null` when wickets = 0 |
| Best bowling | Most wickets in an innings, then fewest runs (Tests also: best match figures) |
| 4w / 5w hauls | Innings with ≥ 4 / ≥ 5 wickets (5w is not also counted as 4w) |
| Maidens | *Definition to confirm in Phase 4* (complete over by one bowler with 0 runs conceded under the rule above) |

## 5. Fielding

- Catches: `caught` wickets where the player is in `fielders`; `caught and
  bowled` counts as a catch for the bowler.
- Stumpings: `stumped` wickets where the player is the fielder.
- Run-out involvement: player appears in `fielders` of a `run out`.
- Substitute fielders may appear; their handling will be documented after the
  first import.

## 6. Splits and context

| Split | Definition | Availability |
|---|---|---|
| Opposition | The other team in the match | All formats |
| Venue / city | `info.venue` (venue registry ID) / `info.city` | City sometimes missing |
| Innings number | 1st/2nd (limited overs), 1st–4th (Tests) | All formats |
| Result context | Won / lost / tied / draw / no result for the player's team | All formats |
| Batting first / chasing | Innings order in limited-overs matches | ODI, T20I |
| Phase (T20I) | Powerplay overs 1–6, middle 7–15, death 16–20 | T20I |
| Phase (ODI) | Overs 1–10, 11–40, 41–50 | ODI |
| Phase (Test) | — | **Not available** (no session data) |

Phases use the over number (`over` is 0-based in the data, shown 1-based).
Reduced-overs matches (`target.overs` or `info.overs` smaller than the
standard) are flagged; whether to include them in phase splits is decided in
Phase 4.

## 7. Recent form and head-to-head

- **Recent form:** the player's last N innings in a format, ordered by match
  date then innings number.
- **Together:** matches where both players are in the same team's XI.
- **Against (batter vs bowler):** deliveries where one is the batter and the
  other the bowler; uses the batting and bowling rules above.
