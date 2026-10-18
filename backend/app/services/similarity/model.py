"""Player similarity: feature definitions, eligibility, standardisation and scoring.

Pure functions only (no database), so every rule here is unit-tested directly. The method is
described for users in ``docs/statistics-definitions.md`` (Player similarity).

Method
------
1. **Profiles, not one universal score.** A player is compared as a *batter* (batting features),
   a *bowler* (bowling features) or an *all-rounder* (both), always within one format. The pool
   for a profile contains only players who meet that profile's minimum sample in that format,
   so specialist batters are never scored against specialist bowlers on one misleading scale.
2. **Features** are rates computed from the statistics engine's counts with the engine's own
   ``ratio`` rule (identical to the player statistics shown elsewhere on the site).
3. **Minimum samples** (see ``MINIMUMS``) keep tiny samples out of the pool *and* out of the
   standardisation, so a player with 3 innings and a strike rate of 250 can neither appear as a
   match nor distort everyone else's scores.
4. **Standardisation.** Each feature is converted to a z-score with the pool mean and population
   standard deviation, then clipped to +-3 so one extreme value cannot dominate.
5. **Missing values** (a rate whose denominator is zero, e.g. boundary % with no runs) are never
   replaced by 0 or by the mean: two players are compared only on the features both have, and a
   pair sharing fewer than ``MIN_SHARED_FEATURES`` features is not scored.
6. **Scoring.** Neighbours are ranked by the root-mean-square difference of their z-scores
   (``rms_difference``: the typical gap, in standard deviations, across the shared features).
   ``similarity_score = 100 * exp(-rms_difference)``: 100 = identical standardised profile,
   about 61 = half a standard deviation apart on average, about 37 = one standard deviation.
   The cosine similarity of the z-score vectors is also reported: it measures whether two
   profiles point the same way relative to the pool average, but it ignores magnitude (a
   slightly-above-average and a far-above-average player can have cosine 1), which is why it
   is not used for ranking on its own.
7. **Determinism.** Ties are broken by player ID; the same data and settings always give the
   same order.

Similarity describes how alike two players' *recorded* statistical profiles are in the imported
matches. It is not a prediction of future performance and not a judgement that two players are
equally skilled.
"""

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from app.services.stats.rules import ratio

Z_CLIP = 3.0
MIN_SHARED_FEATURES = 3


class Profile(StrEnum):
    batting = "batting"
    bowling = "bowling"
    allround = "allround"


@dataclass(frozen=True, slots=True)
class Counts:
    """Per-player, per-format totals (one ``player_format_features`` row)."""

    person_id: str
    name: str
    matches: int = 0
    bat_innings: int = 0
    bat_runs: int = 0
    bat_balls: int = 0
    bat_dismissals: int = 0
    bat_fours: int = 0
    bat_sixes: int = 0
    bat_dots: int = 0
    bowl_innings: int = 0
    bowl_legal_balls: int = 0
    bowl_runs: int = 0
    bowl_wickets: int = 0
    bowl_dots: int = 0
    catches: int = 0
    stumpings: int = 0
    run_out_involvements: int = 0


@dataclass(frozen=True, slots=True)
class Feature:
    key: str
    label: str
    compute: Callable[[Counts], float | None]
    # How to read a higher value (used in explanations, never in scoring).
    higher_means: str


BATTING_FEATURES: tuple[Feature, ...] = (
    Feature(
        "batting_average",
        "Batting average",
        lambda c: ratio(c.bat_runs, c.bat_dismissals),
        "more runs per dismissal",
    ),
    Feature(
        "batting_strike_rate",
        "Batting strike rate",
        lambda c: ratio(c.bat_runs, c.bat_balls, 100),
        "faster scoring",
    ),
    Feature(
        "batting_dot_percentage",
        "Dot-ball % (batting)",
        lambda c: ratio(c.bat_dots, c.bat_balls, 100),
        "more scoreless balls faced",
    ),
    Feature(
        "boundary_percentage",
        "Runs from boundaries %",
        lambda c: ratio(4 * c.bat_fours + 6 * c.bat_sixes, c.bat_runs, 100),
        "more reliance on boundaries",
    ),
    Feature(
        "balls_per_innings",
        "Balls faced per innings",
        lambda c: ratio(c.bat_balls, c.bat_innings),
        "longer innings (often reflects batting position)",
    ),
)

BOWLING_FEATURES: tuple[Feature, ...] = (
    Feature(
        "economy",
        "Economy rate",
        lambda c: ratio(c.bowl_runs, c.bowl_legal_balls, 6),
        "more runs conceded per over",
    ),
    Feature(
        "bowling_strike_rate",
        "Bowling strike rate",
        lambda c: ratio(c.bowl_legal_balls, c.bowl_wickets),
        "more balls per wicket",
    ),
    Feature(
        "bowling_dot_percentage",
        "Dot-ball % (bowling)",
        lambda c: ratio(c.bowl_dots, c.bowl_legal_balls, 100),
        "more scoreless balls bowled",
    ),
    Feature(
        "balls_bowled_per_innings",
        "Balls bowled per innings",
        lambda c: ratio(c.bowl_legal_balls, c.bowl_innings),
        "heavier bowling workload",
    ),
)

PROFILE_FEATURES: dict[Profile, tuple[Feature, ...]] = {
    Profile.batting: BATTING_FEATURES,
    Profile.bowling: BOWLING_FEATURES,
    Profile.allround: BATTING_FEATURES + BOWLING_FEATURES,
}


@dataclass(frozen=True, slots=True)
class Minimums:
    """Minimum sample in one format. Rates from small samples are noisy: a ratio built on n
    events has a relative standard error of roughly 1/sqrt(n) (10 dismissals ~ +-32%,
    15 wickets ~ +-26%), and strike rates/economy need enough balls to settle."""

    innings: int
    batting_balls: int
    dismissals: int
    bowling_balls: int
    wickets: int


MINIMUMS: dict[str, Minimums] = {
    "TEST": Minimums(innings=10, batting_balls=600, dismissals=10, bowling_balls=1200, wickets=15),
    "ODI": Minimums(innings=10, batting_balls=300, dismissals=10, bowling_balls=600, wickets=15),
    "T20I": Minimums(innings=10, batting_balls=150, dismissals=8, bowling_balls=240, wickets=10),
    # IPL is a separate pool (franchise T20, compared only with other IPL records).
    "IPL": Minimums(innings=10, batting_balls=150, dismissals=8, bowling_balls=240, wickets=10),
}


def batting_shortfalls(c: Counts, m: Minimums) -> list[str]:
    problems = []
    if c.bat_innings < m.innings:
        problems.append(f"{c.bat_innings} batting innings (minimum {m.innings})")
    if c.bat_balls < m.batting_balls:
        problems.append(f"{c.bat_balls} balls faced (minimum {m.batting_balls})")
    if c.bat_dismissals < m.dismissals:
        problems.append(f"{c.bat_dismissals} dismissals (minimum {m.dismissals})")
    return problems


def bowling_shortfalls(c: Counts, m: Minimums) -> list[str]:
    problems = []
    if c.bowl_innings < m.innings:
        problems.append(f"{c.bowl_innings} bowling innings (minimum {m.innings})")
    if c.bowl_legal_balls < m.bowling_balls:
        problems.append(f"{c.bowl_legal_balls} legal balls bowled (minimum {m.bowling_balls})")
    if c.bowl_wickets < m.wickets:
        problems.append(f"{c.bowl_wickets} wickets (minimum {m.wickets})")
    return problems


def shortfalls(c: Counts, profile: Profile, m: Minimums) -> list[str]:
    """Why ``c`` is not eligible for ``profile`` (empty list = eligible)."""
    if profile is Profile.batting:
        return batting_shortfalls(c, m)
    if profile is Profile.bowling:
        return bowling_shortfalls(c, m)
    return batting_shortfalls(c, m) + bowling_shortfalls(c, m)


def eligible_profiles(c: Counts, m: Minimums) -> list[Profile]:
    return [p for p in Profile if not shortfalls(c, p, m)]


def default_profile(c: Counts, m: Minimums) -> Profile:
    """The player's main role in this format. If they qualify as both batter and bowler, the role
    with more balls involved (balls faced v legal balls bowled) wins, so a specialist bowler who
    has batted enough is still shown as a bowler first. Otherwise the one they qualify for, and
    batting when neither (the response then explains the shortfall)."""
    batting_ok = not batting_shortfalls(c, m)
    bowling_ok = not bowling_shortfalls(c, m)
    if batting_ok and bowling_ok:
        return Profile.bowling if c.bowl_legal_balls > c.bat_balls else Profile.batting
    if bowling_ok:
        return Profile.bowling
    return Profile.batting


@dataclass(frozen=True, slots=True)
class FeatureStats:
    key: str
    mean: float
    sd: float
    players: int  # pool members with a value for this feature


def values_for(c: Counts, features: Sequence[Feature]) -> dict[str, float]:
    """Feature values that exist (missing rates are omitted, never set to 0)."""
    out = {}
    for f in features:
        value = f.compute(c)
        if value is not None and math.isfinite(value):
            out[f.key] = value
    return out


def pool_statistics(
    pool_values: Iterable[dict[str, float]], features: Sequence[Feature]
) -> dict[str, FeatureStats]:
    """Mean and population standard deviation of each feature over the pool. A feature with
    fewer than two values or zero spread cannot be standardised and is left out."""
    columns: dict[str, list[float]] = {f.key: [] for f in features}
    for values in pool_values:
        for key, value in values.items():
            if key in columns:
                columns[key].append(value)
    stats = {}
    for key, column in columns.items():
        if len(column) < 2:
            continue
        mean = math.fsum(column) / len(column)
        sd = math.sqrt(math.fsum((x - mean) ** 2 for x in column) / len(column))
        if sd > 0:
            stats[key] = FeatureStats(key, mean, sd, len(column))
    return stats


def standardise(values: dict[str, float], stats: dict[str, FeatureStats]) -> dict[str, float]:
    return {
        key: max(-Z_CLIP, min(Z_CLIP, (value - stats[key].mean) / stats[key].sd))
        for key, value in values.items()
        if key in stats
    }


@dataclass(frozen=True, slots=True)
class PairScore:
    shared: tuple[str, ...]
    rms_difference: float
    cosine: float | None
    score: float


def compare(a: dict[str, float], b: dict[str, float]) -> PairScore | None:
    """Score two standardised profiles on the features both have (``None`` if too few)."""
    shared = tuple(sorted(set(a) & set(b)))
    if len(shared) < MIN_SHARED_FEATURES:
        return None
    rms = math.sqrt(math.fsum((a[k] - b[k]) ** 2 for k in shared) / len(shared))
    dot = math.fsum(a[k] * b[k] for k in shared)
    norm = math.sqrt(math.fsum(a[k] ** 2 for k in shared)) * math.sqrt(
        math.fsum(b[k] ** 2 for k in shared)
    )
    cosine = dot / norm if norm > 0 else None
    return PairScore(shared, rms, cosine, 100 * math.exp(-rms))


@dataclass(slots=True)
class MetricComparison:
    key: str
    label: str
    player_value: float
    candidate_value: float
    z_difference: float  # candidate z minus player z, in pool standard deviations


@dataclass(slots=True)
class Neighbour:
    counts: Counts
    score: PairScore
    metrics: list[MetricComparison] = field(default_factory=list)

    @property
    def closest(self) -> list[MetricComparison]:
        return sorted(self.metrics, key=lambda m: (abs(m.z_difference), m.key))[:2]

    @property
    def largest_differences(self) -> list[MetricComparison]:
        ranked = sorted(self.metrics, key=lambda m: (-abs(m.z_difference), m.key))
        return [m for m in ranked[:2] if abs(m.z_difference) >= 0.5]


@dataclass(slots=True)
class SimilarityOutcome:
    profile: Profile
    eligible: bool
    shortfalls: list[str]
    pool_size: int
    feature_stats: dict[str, FeatureStats]
    player_values: dict[str, float]
    neighbours: list[Neighbour]


def find_similar(
    target: Counts,
    population: Iterable[Counts],
    profile: Profile,
    minimums: Minimums,
    limit: int,
) -> SimilarityOutcome:
    """Nearest neighbours of ``target`` within ``profile`` (target itself excluded)."""
    features = PROFILE_FEATURES[profile]
    problems = shortfalls(target, profile, minimums)
    pool = sorted(
        (c for c in population if not shortfalls(c, profile, minimums)),
        key=lambda c: c.person_id,
    )
    raw = {c.person_id: values_for(c, features) for c in pool}
    stats = pool_statistics(raw.values(), features)
    target_values = values_for(target, features)
    if problems:
        return SimilarityOutcome(profile, False, problems, len(pool), stats, target_values, [])

    target_z = standardise(target_values, stats)
    labels = {f.key: f.label for f in features}
    neighbours = []
    for c in pool:
        if c.person_id == target.person_id:
            continue
        cand_z = standardise(raw[c.person_id], stats)
        score = compare(target_z, cand_z)
        if score is None:
            continue
        metrics = [
            MetricComparison(
                key,
                labels[key],
                target_values[key],
                raw[c.person_id][key],
                cand_z[key] - target_z[key],
            )
            for key in score.shared
        ]
        neighbours.append(Neighbour(c, score, metrics))
    neighbours.sort(key=lambda n: (n.score.rms_difference, n.counts.person_id))
    return SimilarityOutcome(profile, True, [], len(pool), stats, target_values, neighbours[:limit])
