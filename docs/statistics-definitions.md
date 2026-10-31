# Statistics Definitions

Status: **final for Phase 4** (2026-10-16). Implemented in `backend/app/services/stats/`
(rules in `rules.py`, calculations in `batting.py`, `bowling.py`, `fielding.py`, `scorecard.py`,
`aggregate.py`). Every rule below has a unit test in `backend/tests/test_stats_engine.py` built
from explicit delivery scenarios, and is checked against real imported matches in
`backend/tests/test_stats_db.py`. Changing a rule means changing this file and its tests together.

## 1. General principles

- **Formats are separate.** Every statistic is for one format (`TEST`, `ODI`, `T20I`, `IPL`). A
  combined figure is produced only when explicitly requested (`StatsFilter(combine_formats=True)`)
  and is labelled as combined. **A combined figure covers the three international formats only;
  the IPL (a franchise league) is never added to international totals** and is shown only when
  it is the selected format.
- **Coverage is stated.** Statistics cover only matches imported from Cricsheet (locally: matches
  starting 2000-01-01 or later, which in practice means from 2001-12-19 for Tests, 2002-06-27 for
  ODIs and 2005-02-17 for T20Is). Player results report the number of matches and the first/last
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
| IPL season | The year the season was played (= calendar year of the match start date; Cricsheet's labels "2007/08", "2009/10" and "2020/21" mean the 2008, 2010 and 2020 seasons) |
| Team (player filter) | Only matches in which the player was listed for that team (e.g. one IPL franchise, under the name recorded for that match) |

**Phases** (limited overs only; by 1-based over number):

| Format | Powerplay | Middle | Death |
|---|---|---|---|
| T20I | overs 1–6 | 7–15 | 16–20 |
| IPL | overs 1–6 | 7–15 | 16–20 |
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

**Batter v bowler**: see §9a.

## 9a. Batter v bowler

The deliveries counted are those **bowled by the bowler while the batter was on strike**
(`deliveries.batter_id` = batter and `bowler_id` = bowler) in one format, in regular innings.
Every figure uses the same delivery rules as §4–§6 (`Ball.faced`, `Ball.is_legal`,
`Ball.bowler_runs`, `is_credited_to_bowler`); there is no separate scoring implementation.

| Statistic | Definition |
|---|---|
| Runs (batter) | Σ `runs.batter` (includes runs off the bat from a no-ball; byes, leg-byes, wides and penalties are not the batter's) |
| Balls faced | Those deliveries excluding wides (no-balls count) |
| Strike rate | 100 × runs ÷ balls faced; `null` with no balls faced |
| Fours / sixes | As §4 (`non_boundary` 4s and 6s excluded; boundaries off a no-ball count) |
| Dots (batter) | Balls faced with no run off the bat (a bye or leg-bye ball is a batter dot); dot-ball % = 100 × dots ÷ balls faced |
| Deliveries (bowler) | All of them, including wides and no-balls |
| Legal balls / overs | Neither wide nor no-ball; overs = legal balls as `overs.balls` |
| Runs conceded | `runs.batter` + `wides` + `noballs` (a wide that went for four counts 5). Byes, leg-byes and penalty runs are **not** charged and are reported separately as `extras_not_charged` |
| Wickets / dismissals | Dismissals **of this batter** on these deliveries whose kind is credited to the bowler (§3: bowled, caught, caught and bowled, lbw, stumped, hit wicket; stumped and hit wicket also off a wide). The bowler's wickets and the batter's dismissals are the same number |
| Not-credited dismissals | Other dismissals of the batter on these deliveries (run out, obstructing the field, …) are listed by kind but are **not** wickets and are not in any average. Retired hurt / retired not out are not dismissals. A non-striker run out is not part of the matchup |
| Batting average | Runs ÷ credited dismissals; `null` with none |
| Economy | Runs conceded ÷ (legal balls ÷ balls per over); `null` with no legal balls |
| Bowling average | Runs conceded ÷ wickets; `null` with no wickets |
| Bowling strike rate | Legal balls ÷ wickets; `null` with no wickets |
| Dots (bowler) | Legal balls with no runs charged to the bowler (§5) |
| Matches / innings | Matches / innings with at least one delivery from the bowler to the batter (a wide counts) |

Batting average and bowling average differ when wides or no-balls were bowled to the batter (the
batter is not credited with them; the bowler is charged). Identity checked in the tests: runs
conceded + byes + leg-byes + penalty runs = Σ `runs.total` on these deliveries.

- **Super overs** are excluded, as everywhere (§1); the number of super-over deliveries between
  the two is reported (`super_over_deliveries_excluded`) so the exclusion is visible.
- **Formats** are never combined: one format per request and no "all formats" option, so IPL is
  never added to international figures.
- **Filters**: dates/season, venue and innings as §9; `opponent` is the batter's opponent, i.e.
  the bowling side (as for batting statistics); `phase` uses the §9 over ranges (ODI, T20I, IPL).
- **Match by match**: the same figures per match and per innings (Tests can have two innings in a
  match). Per-innings figures sum to the match, and matches to the total.
- **No meetings**: zero counts, `null` rates and an empty match list, never invented values.
- Verified in `backend/tests/test_matchup.py`: all 904 batter/bowler pairs in the 24 fixture
  matches (all four formats) are re-counted from the raw Cricsheet JSON and must agree exactly;
  `test_stats_engine.py` covers wides, no-balls, byes, leg-byes, penalty runs, non-boundary fours,
  credited and non-credited dismissals, super overs and phases with hand-built deliveries.

## 10. Abandoned, incomplete and unusual matches

- **No result / abandoned after play started**: deliveries that were bowled count towards
  individual statistics (standard scoring practice); team result is "no result".
- **No innings at all**: the match counts as an appearance but contributes no batting or
  bowling. None exist in the imported data (checked on the 2000+ data, 2026-10-17).
- **Innings without deliveries** (e.g. forfeited): no batting/bowling lines; the scorecard shows
  0 for 0 in 0.0 overs and `forfeited = true`.
- **Unusual structures**: Tests with 3 innings (innings victory or rain) and limited-overs matches
  with only 1 innings (no result) are handled naturally; super-over innings are excluded from
  player records.
- **Shortened matches** (D/L etc.): statistics use the deliveries actually bowled. Targets and
  margins are reported as the source states them.

## 11. Format differences

| | Test | ODI | T20I | IPL |
|---|---|---|---|---|
| Innings per side | up to 2 | 1 | 1 | 1 |
| Phase splits | not available | 1–10 / 11–40 / 41–50 | 1–6 / 7–15 / 16–20 | 1–6 / 7–15 / 16–20 |
| Best match figures | meaningful (two innings) | = best innings | = best innings | = best innings |
| Overs limit | none (`null`) | 50 | 20 | 20 |

IPL scoring rules are the same as for T20Is. **Impact Player** substitutes (2023 onwards) and
the players they replace are both listed in the team's squad by Cricsheet, so both are credited
with the match (matches played counts them; only deliveries they actually faced, bowled or
fielded count towards their batting, bowling and fielding).

## 12. Verification

- `python -m app.services.stats.reconcile` recomputes every scorecard in the database and
  compares it with independent SQL aggregates and with the source's own targets and result
  margins (read-only).
- **Internal consistency** checks (totals, wickets, batting/bowling identities, balls) must all
  pass. They pass for all 7,118 imported matches (15,729 innings; re-run 2026-10-17 after the
  2000+ backfill, 186 s). Before that they passed for the 2,627 matches from 2023 onward.
- **Agreement with other source fields** reports source discrepancies without changing data. Of
  5,497 checked targets and 3,240 checked run margins, two disagree within the source itself
  (both T20Is; the historical matches added none):
  - 1495657 (Romania v Luxembourg, 2025-07-26): the deliveries give 178 v 133, a 45-run margin,
    but `outcome.by.runs` is 46. The stated target (179) agrees with the deliveries, so the
    margin field is the likely error.
  - 1457218 (United Arab Emirates v Bhutan, 2024-11-19): the deliveries give a first-innings
    total of 166, but the target of 169 implies 168. The stated margin (63 = 166 − 103) agrees
    with the deliveries, so the target field is the likely error.
  Neither can be resolved from the source, so both remain documented warnings. The engine reports
  the totals the ball-by-ball data supports.
- **Automatic updates** (data-sources.md §7a) run the same reconciliation on every batch of new
  matches *inside the import transaction*: the batch is committed only if every internal check
  passes, so published statistics never include an unreconciled match. Source-field
  discrepancies in new matches are recorded as warnings, as above. No statistic is cached:
  career, format, split and batter-v-bowler figures are recomputed from the deliveries on every
  request, so they include new matches as soon as they are committed, and IPL matches stay out
  of international totals by the same format rules (§11). Similarity features (§14) are the only
  derived table; the update rebuilds them for the formats that gained matches.

## 13. Known limitations

- Coverage is limited to imported Cricsheet matches (see data-sources.md); career figures are
  not official career records.
- Run-out direct hits, wicket-keeper catches and fielding positions are not available.
- Appearances include listed replacements without knowing when they joined.
- Venue identity is by name and city as written in each match, so a ground written two ways
  appears as two venues.
- Statistics are computed per request from deliveries; with full careers (2000+ data) a heavy
  player needs 30,000–60,000 deliveries per unfiltered request, taking 2–5 s locally (see api.md
  "Performance"). Pre-computed per-innings tables can be added later if lower latency is needed.
- Figures mix eras: scoring rates changed between 2001 and 2026, and nothing is era-adjusted.

## 14. Player similarity (Phase 8)

Implemented in `backend/app/services/similarity/` (`model.py`: pure rules, `build.py`: feature
build, `service.py`: lookup) and exposed as `GET /api/v1/players/{id}/similar`. Unit tests:
`backend/tests/test_similarity_unit.py`; database and API tests: `test_similarity_db.py`.

**What it answers.** "Which players have the most similar *recorded* statistical profile to this
player in this format?" It is descriptive. It is **not** a prediction of future performance and
not a statement that two players are equally skilled (samples, eras, opponents, conditions and
batting positions differ).

**Inputs.** For each player and format, the build (`python -m app.services.similarity build`)
runs every imported match through the engine's own functions (§4, §5, §7) and stores raw counts
in `player_format_features`. All rates below are recomputed from those counts with the same
`ratio` rule as everywhere else, so they equal the player's statistics page for that format with
no filters (a test checks this for every player). Similarity always uses all imported matches of
the format; date and opponent filters are not applied.

**Profiles (no single universal score).** A player is compared as one of:

| Profile | Features (all from §4/§5) |
|---|---|
| Batting | batting average, batting strike rate, dot-ball % faced, % of runs from boundaries, balls faced per innings |
| Bowling | economy, bowling strike rate, dot-ball % bowled, legal balls bowled per innings |
| All-round | all nine |

Bowling average is not a separate feature because it equals economy × strike rate ÷ 6 and would
double-count the same information. Fielding (catches, stumpings, run-out involvements) is shown
as context but not scored: it depends heavily on position and wicket-keeping and is sparse.

**Minimum samples** (a player must meet them to be in the pool or to get results):

| Format | Innings | Batting: balls faced, dismissals | Bowling: legal balls, wickets |
|---|---|---|---|
| Test | 10 | 600, 10 | 1,200, 15 |
| ODI | 10 | 300, 10 | 600, 15 |
| T20I | 10 | 150, 8 | 240, 10 |
| IPL | 10 | 150, 8 | 240, 10 |

The IPL has its own pool: IPL players are compared only with other IPL records, never with
international ones.

A rate built on *n* events has a relative standard error of roughly 1/√n (10 dismissals ≈ ±32%,
15 wickets ≈ ±26%), and strike rates and economy need enough balls to settle. Without minimums,
a player with two innings at a strike rate of 250 would dominate both the results and the pool
statistics. `min_innings` can raise (never lower) the innings minimum.

**Standardisation.** Each feature becomes a z-score using the mean and population standard
deviation of the eligible pool for that format and profile, clipped to ±3 so one extreme value
cannot dominate. A feature with no spread in the pool is not used.

**Missing values.** A rate that cannot be calculated is never replaced by 0 or by the mean. Two
players are compared on the features both have; a pair sharing fewer than 3 features is not
scored. (With the minimums above, every core rate is normally available.)

**Score.** Neighbours are ranked by the root-mean-square difference of the shared z-scores
(`rms_difference`: the typical gap in pool standard deviations).
`similarity_score = 100 × exp(−rms_difference)`: 100 = identical standardised profile, ≈ 61 =
half a standard deviation apart on average, ≈ 37 = one standard deviation. The cosine similarity
of the two z-score vectors is also returned: it says whether the profiles point the same way
relative to the pool average, but it ignores magnitude (a slightly-above-average and a
far-above-average player can have cosine 1), so it is not used for ranking. Ties are broken by
player ID, so the same data always gives the same order.

**Explanations.** Each result lists every compared metric with both players' real values and the
gap in standard deviations, the two closest metrics, and up to two largest gaps (only gaps of at
least 0.5 SD are called differences).

**Limitations.** Profiles mix eras (2001–2026) without adjusting for changing scoring rates;
players whose careers are only partly covered are compared on the covered part; batting
position, opposition strength and conditions are not modelled; the features describe outcomes,
not technique. Features must be rebuilt after each import (`features_stale` in the API says when
the stored build no longer matches the number of imported matches).
