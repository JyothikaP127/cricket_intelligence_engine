# Statistics Definitions

Status: **final for Phase 4** (2026-10-16). Implemented in `backend/app/services/stats/`
(rules in `rules.py`, calculations in `batting.py`, `bowling.py`, `fielding.py`, `scorecard.py`,
`aggregate.py`). Every rule below has a unit test in `backend/tests/test_stats_engine.py` built
from explicit delivery scenarios, and is checked against real imported matches in
`backend/tests/test_stats_db.py`. Changing a rule means changing this file and its tests together.

## 1. General principles

- **Formats are separate.** Every statistic is for one format (`TEST`, `ODI`, `T20I`). A combined
  figure is produced only when explicitly requested (`StatsFilter(combine_formats=True)`) and is
  labelled as combined.
- **Coverage is stated.** Statistics cover only matches imported from Cricsheet (locally: matches
  starting 2023-01-01 or later). Player results report the number of matches and the first/last
  match dates they are based on. See [data-sources.md §6](data-sources.md#6-coverage-and-limitations).
- **Unavailable is not zero.** A rate whose denominator is zero (average with no dismissals,
  strike rate with no balls, economy with no legal balls) is `null`, never 0 or infinity. A value
  that cannot be determined from the data is `null` or an explicit "not available" result.
  Counts of things that genuinely did not happen (e.g. 0 sixes in a recorded innings) are 0.
- **Identity.** Players are identified by their Cricsheet registry ID (8 hex characters), never by
  display name.
- **Super overs** are excluded from all batting, bowling and fielding records (they are stored and
  shown in match scorecards, flagged `is_super_over`).
- **Source order.** Deliveries are processed in the order Cricsheet records them (match date,
  match, innings number, delivery sequence).

## 2. Source semantics (Cricsheet JSON)

| Field | Meaning |
|---|---|
| `runs.batter` | Runs credited to the batter, including runs off the bat from a no-ball |
| `extras.wides` | Wide runs: the one-run penalty plus any runs run or boundary off the wide |
| `extras.noballs` | The no-ball penalty only (runs off the bat are in `runs.batter`) |
| `extras.byes` / `legbyes` | Byes / leg-byes (also when they come off a no-ball) |
| `extras.penalty` | Penalty runs awarded on that delivery |
| `runs.total` | `runs.batter + runs.extras` (verified for every stored delivery) |
| `innings.penalty_runs.pre` / `post` | Penalty runs added to this innings' total before its first ball / after its last ball (verified: with them included, all 2023+ targets reconcile, e.g. ODI 1486776 with 10 pre-innings runs) |
| `runs.non_boundary` | The 4 or 6 was not a boundary (e.g. four all run, overthrows) |

## 3. Dismissals

| Kind (as recorded) | Batter out? | Team wicket? | Credited to bowler? | Fielding credit |
|---|---|---|---|---|
| bowled | yes | yes | yes | — |
| caught | yes | yes | yes | catch to each named fielder |
| caught and bowled | yes | yes | yes | catch to the bowler (source lists no fielder) |
| lbw | yes | yes | yes | — |
| stumped | yes | yes | yes (also off a wide) | stumping to the named fielder |
| hit wicket | yes | yes | yes (also off a wide) | — |
| run out | yes | yes | **no** | run-out involvement to each named fielder |
| obstructing the field | yes | yes | no | — |
| handled the ball | yes | yes | no | — |
| hit the ball twice | yes | yes | no | — |
| timed out | yes (innings counted, 0 balls) | yes | no | — |
| retired out | **yes** (Law 25.4.3: retiring without the umpire's consent, not for injury/illness) | yes | no | — |
| retired hurt | **no** (not out) | no | no | — |
| retired not out | **no** (not out; Law 25.4.2 wording used in newer Cricsheet files for retiring through illness/injury) | no | no | — |
| any other / future kind | yes (conservative) | yes | no | — |

Resolved rules for unusual cases:
- **Retired hurt, then returns.** The batter's last wicket event in the innings decides: if they
  return and are dismissed, the innings is out; if they never return, it is not out.
- **Two wickets on one delivery** (8 cases in the data, e.g. a catch plus a retirement or a timed
  out recorded on the same ball): each wicket is applied to its own `player_out`.
- **Player out who is not at the crease** (e.g. timed out): still counts as a batting innings
  with 0 balls faced.
- **Run out of the non-striker**: a dismissal of the non-striker; their innings counts even with
  0 balls faced.
- `retired out` and `retired not out` occur in the data although Cricsheet's format page does not
  list them; the importer flags them as `undocumented_wicket_kind` and the rules above apply.

## 4. Batting

| Statistic | Definition |
|---|---|
| Batting innings | The player was on strike or at the non-striker's end for at least one delivery of the innings, or was dismissed in it (e.g. timed out). Otherwise: did not bat |
| Runs | Σ `runs.batter` on deliveries the player faced |
| Balls faced | Deliveries faced **excluding wides**; no-balls count as balls faced |
| Dismissals | Innings whose final status is out (table in §3) |
| Not outs | Innings − dismissals |
| Average | Runs ÷ dismissals; `null` if no dismissals |
| Strike rate | 100 × runs ÷ balls faced; `null` if no balls faced |
| Fours / sixes | `runs.batter` of 4 / 6 where `non_boundary` is not true (boundaries off no-balls count) |
| Dots | Balls faced with 0 runs to the batter; dot-ball % = 100 × dots ÷ balls faced |
| Boundary % | 100 × (4 × fours + 6 × sixes) ÷ runs; `null` if no runs |
| 50s / 100s | Innings of 50–99 / ≥ 100 (a hundred is not also a fifty) |
| Ducks | Dismissed innings with 0 runs (not-out 0 is not a duck) |
| Highest score | Most runs in an innings; on a tie a not-out innings ranks higher; `null` with no innings |

## 5. Bowling

| Statistic | Definition |
|---|---|
| Bowling innings | Bowled at least one delivery in the innings |
| Deliveries | All deliveries bowled, including wides and no-balls |
| Legal balls | Deliveries that are neither wides nor no-balls |
| Overs | Legal balls as `overs.balls`, using the match's `balls_per_over` (6 in all imported matches) |
| Runs conceded | `runs.batter` + `wides` + `noballs`. **Byes, leg-byes and penalty runs are not charged** |
| Wickets | Dismissals credited to the bowler (§3) |
| Average | Runs conceded ÷ wickets; `null` if no wickets |
| Economy | Runs conceded ÷ (legal balls ÷ balls_per_over); `null` if no legal balls |
| Strike rate | Legal balls ÷ wickets; `null` if no wickets |
| Dots | Legal balls with 0 runs charged to the bowler (byes/leg-byes still a dot for the bowler) |
| Wides / no-balls | Number of wide / no-ball deliveries |
| Maidens | See below |
| Best innings | Most wickets, then fewest runs conceded |
| Best match | Wickets and runs summed over the bowler's innings in one match (meaningful for Tests; equals best innings for limited overs) |
| 4w / 5w | Innings with exactly 4 / with 5 or more wickets (a 5w is not also a 4w) |

**Maidens.** A maiden is a *complete* over bowled *entirely by one bowler* with *no runs charged to
the bowler* (byes and leg-byes do not spoil a maiden; a wide or no-ball does). An over is
complete when it contains `balls_per_over` legal balls, or when the source marks it in
`miscounted_overs` (an umpire-called 5- or 7-ball over; keys are 0-based over numbers). An over
shared by two bowlers (115 in the 2023+ data, e.g. injury mid-over) is not a maiden for either.
An unfinished final over is not a maiden.

## 6. Extras: who is charged

| Extra | Team total | Batter runs | Ball faced | Bowler runs | Legal ball |
|---|---|---|---|---|---|
| Wide (incl. runs off it) | yes | no | no | **yes** | no |
| No-ball penalty | yes | — | yes | **yes** | no |
| Runs off the bat from a no-ball | yes | yes | yes | yes | no |
| Bye / leg-bye | yes | no | yes | no | yes |
| Bye / leg-bye off a no-ball | yes | no | yes | no (the no-ball penalty is) | no |
| Penalty runs on a delivery | yes | no | — | no | — |
| Penalty runs before/after the innings | yes | no | — | no | — |

## 7. Fielding

- **Catches**: `caught` wickets where the player is a named fielder, plus `caught and bowled`
  where they are the bowler.
- **Stumpings**: `stumped` wickets where the player is the named fielder.
- **Run-out involvements**: every named fielder in a `run out` is credited once. The source does
  not say who threw and who broke the stumps, so direct hits cannot be separated.
- **Substitute fielders** (marked `substitute: true`): counted separately as
  `catches_as_substitute` / `stumpings_as_substitute` / `run_outs_as_substitute`, **not** in the
  player's own totals, because they happened in a match the player was not playing. Unnamed
  substitutes (14 catches in 2023+) cannot be credited to anyone.
- Wicket-keeping catches cannot be separated from other catches (the source has no keeper role).

## 8. Team totals, scorecards and fall of wickets

- **Innings total** = Σ `runs.total` over the innings + penalty runs before and after the innings.
- **Wickets** = dismissals in the innings excluding `retired hurt` / `retired not out`.
- **Extras** = wides + no-balls + byes + leg-byes + delivery penalty runs (pre/post-innings penalty
  runs are shown separately).
- **Run rate** = total ÷ (legal balls ÷ balls_per_over); `null` with no legal balls.
- **Batting order** = order of first appearance at the crease (on strike or non-striker); a batter
  dismissed without appearing (timed out) is placed at that point.
- **Did not bat** = players listed for the batting team (`info.players`) who never appeared. Without
  a squad list the list is empty (unknown), not "everyone batted".
- **Fall of wickets**: wicket number, player out, team score when it fell (including pre-innings
  penalty runs and every run up to and including that delivery), and over as
  `completed overs.legal balls in the current over` (e.g. `17.4`).
- Identities that always hold (and are checked): Σ batter runs + extras + innings penalty runs =
  total; Σ bowler runs + byes + leg-byes + delivery penalties + innings penalty runs = total;
  bowler wickets + other dismissals = wickets = fall-of-wicket entries.

## 9. Matches, splits and context

| Item | Definition |
|---|---|
| Matches (appearances) | Matches where the player is listed in `info.players` for their team. Concussion and other match replacements are listed by the source and count as appearances (the source does not say when they joined) |
| Team result | The player's team won / lost / tied / drawn / no result (from `outcome`); ties won in a super over or bowl-out are also counted as `super_over_wins`. Team results are reported separately from individual statistics |
| Opponent | Batting: the bowling side of the innings. Bowling: the batting side |
| Venue | The match venue record (`venues`, by name + city); matches without a venue appear under `null` |
| Innings number | Position of the innings in the match (1–2 limited overs; 1–4 Tests) |
| Date range | Match **start** date, inclusive |
| Year | Calendar year of the match start date |

**Phases** (limited overs only; by 1-based over number):

| Format | Powerplay | Middle | Death |
|---|---|---|---|
| T20I | overs 1–6 | 7–15 | 16–20 |
| ODI | overs 1–10 | 11–40 | 41–50 |
| Test | not available | — | — |

- These are fixed over ranges, **not** the powerplays recorded for a match.
- Phases use the format's standard ranges even in reduced-overs matches (e.g. a 7-over rain
  match has only powerplay and middle overs).
- They do not use `info.overs`, which is wrong in 8 T20Is that say 50 overs (now flagged
  `overs_limit_above_format_standard` by the importer).
- Within a phase, a batting innings counts only if the batter faced a ball or was dismissed in
  that phase. Dismissals count in the phase of the wicket ball, and bowling uses the deliveries
  bowled in the phase. Phase totals add up to the overall totals.

**Recent form**: the player's last N appearances in a format, oldest first. Each match lists every
batting and bowling innings; an empty batting list means "did not bat", not a score of 0.

**Head-to-head (v a team)**: the player's batting and bowling against that team (with the
opponent rules above), plus, separately, their team's results in those matches.

**Batter v bowler**: deliveries from that bowler to that batter in regular innings: runs, balls
faced (no wides), fours, sixes, dots, innings in which they met, and dismissals of the batter
**credited to that bowler** (a run out off the bowler's delivery does not count). Average and strike
rate follow §4 and are `null` with zero denominators.

## 10. Abandoned, incomplete and unusual matches

- **No result / abandoned after play started**: deliveries that were bowled count towards
  individual statistics (standard scoring practice); team result is "no result".
- **No innings at all**: the match counts as an appearance but contributes no batting or
  bowling. None exist in the 2023+ data.
- **Innings without deliveries** (e.g. forfeited): no batting/bowling lines; the scorecard shows
  0 for 0 in 0.0 overs and `forfeited = true`.
- **Unusual structures**: Tests with 3 innings (innings victory or rain) and limited-overs matches
  with only 1 innings (no result) are handled naturally; super-over innings are excluded from
  player records.
- **Shortened matches** (D/L etc.): statistics use the deliveries actually bowled. Targets and
  margins are reported as the source states them.

## 11. Format differences

| | Test | ODI | T20I |
|---|---|---|---|
| Innings per side | up to 2 | 1 | 1 |
| Phase splits | not available | 1–10 / 11–40 / 41–50 | 1–6 / 7–15 / 16–20 |
| Best match figures | meaningful (two innings) | = best innings | = best innings |
| Overs limit | none (`null`) | 50 | 20 |

## 12. Verification

- `python -m app.services.stats.reconcile` recomputes every scorecard in the database and
  compares it with independent SQL aggregates and with the source's own targets and result
  margins (read-only).
- **Internal consistency** checks (totals, wickets, batting/bowling identities, balls) must all
  pass. They pass for all 2,627 imported matches (5,514 innings).
- **Agreement with other source fields** reports source discrepancies without changing data. On
  2026-10-16, two 2023+ matches disagree within the source itself:
  - 1495657: the deliveries give a 45-run margin, but the stated margin is 46.
  - 1457218: the deliveries give a first-innings total of 166, but the target of 169 implies 168.
  The engine reports the totals the ball-by-ball data supports.

## 13. Known limitations

- Coverage is limited to imported Cricsheet matches (see data-sources.md); career figures are
  not official career records.
- Run-out direct hits, wicket-keeper catches and fielding positions are not available.
- Appearances include listed replacements without knowing when they joined.
- Venue identity is by name and city as written in each match, so a ground written two ways
  appears as two venues.
- Statistics are computed per request from deliveries; heavy players need a few thousand rows per
  query (see architecture.md for timings). Pre-computed tables can be added later if the API needs
  them.
