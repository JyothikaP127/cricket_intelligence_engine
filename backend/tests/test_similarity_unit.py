"""Player-similarity model: features, eligibility, standardisation, scoring (no database)."""

import math

import pytest

from app.services.similarity.model import (
    BATTING_FEATURES,
    MIN_SHARED_FEATURES,
    MINIMUMS,
    Z_CLIP,
    Counts,
    Feature,
    Minimums,
    Profile,
    compare,
    default_profile,
    eligible_profiles,
    find_similar,
    pool_statistics,
    shortfalls,
    standardise,
    values_for,
)

SMALL = Minimums(innings=5, batting_balls=50, dismissals=3, bowling_balls=60, wickets=3)


def batter(pid: str, runs: int, balls: int, outs: int = 10, innings: int = 20, **extra) -> Counts:
    """A batter with derived dots/boundaries so features vary with the inputs."""
    return Counts(
        person_id=pid,
        name=pid.upper(),
        matches=innings,
        bat_innings=innings,
        bat_runs=runs,
        bat_balls=balls,
        bat_dismissals=outs,
        bat_fours=extra.get("fours", runs // 20),
        bat_sixes=extra.get("sixes", runs // 60),
        bat_dots=extra.get("dots", balls // 3),
    )


def bowler(pid: str, runs: int, balls: int, wickets: int, innings: int = 20, dots: int = 0):
    return Counts(
        person_id=pid,
        name=pid.upper(),
        matches=innings,
        bowl_innings=innings,
        bowl_legal_balls=balls,
        bowl_runs=runs,
        bowl_wickets=wickets,
        bowl_dots=dots or balls // 2,
    )


def test_features_use_engine_ratio_and_omit_missing_values() -> None:
    c = batter("a0000001", runs=500, balls=400, outs=10, innings=20, fours=50, sixes=10, dots=150)
    v = values_for(c, BATTING_FEATURES)
    assert v == pytest.approx(
        {
            "batting_average": 50.0,
            "batting_strike_rate": 125.0,
            "batting_dot_percentage": 37.5,
            "boundary_percentage": 100 * (4 * 50 + 6 * 10) / 500,
            "balls_per_innings": 20.0,
        }
    )
    # No dismissals and no runs: average and boundary % cannot be calculated -> absent, not 0.
    blank = batter("a0000002", runs=0, balls=30, outs=0, innings=3, fours=0, sixes=0, dots=30)
    v = values_for(blank, BATTING_FEATURES)
    assert "batting_average" not in v and "boundary_percentage" not in v
    assert v["batting_strike_rate"] == 0.0  # a real zero (0 runs off 30 balls) is kept


def test_minimum_samples_per_profile() -> None:
    m = MINIMUMS["ODI"]
    good = batter("a0000001", runs=900, balls=900, outs=20, innings=25)
    assert shortfalls(good, Profile.batting, m) == []
    assert shortfalls(good, Profile.bowling, m)  # never bowled
    assert eligible_profiles(good, m) == [Profile.batting]
    assert default_profile(good, m) is Profile.batting

    tiny = batter("a0000002", runs=80, balls=40, outs=1, innings=2)
    problems = shortfalls(tiny, Profile.batting, m)
    assert any("batting innings" in p for p in problems)
    assert any("balls faced" in p for p in problems)
    assert any("dismissals" in p for p in problems)

    spinner = bowler("b0000001", runs=900, balls=1200, wickets=40, innings=30)
    assert default_profile(spinner, m) is Profile.bowling
    # All-round requires both minimums.
    assert shortfalls(spinner, Profile.allround, m)


def test_pool_statistics_and_clipped_z_scores() -> None:
    stats = pool_statistics(
        [{"x": 1.0, "y": 5.0}, {"x": 3.0, "y": 5.0}, {"x": 5.0}],
        [Feature("x", "X", lambda c: None, ""), Feature("y", "Y", lambda c: None, "")],
    )
    assert stats["x"].mean == 3.0
    assert stats["x"].sd == pytest.approx(math.sqrt(8 / 3))
    assert "y" not in stats  # zero spread cannot be standardised
    z = standardise({"x": 1000.0, "y": 5.0}, stats)
    assert z == {"x": Z_CLIP}  # clipped; unstandardisable feature dropped


def test_compare_identical_symmetric_and_too_few_shared() -> None:
    a = {"p": 0.5, "q": -1.0, "r": 2.0}
    same = compare(a, dict(a))
    assert same is not None
    assert same.rms_difference == 0 and same.score == 100 and same.cosine == pytest.approx(1.0)
    b = {"p": 0.0, "q": 1.0, "r": 2.0}
    ab, ba = compare(a, b), compare(b, a)
    assert ab.rms_difference == pytest.approx(ba.rms_difference)
    assert ab.score == pytest.approx(100 * math.exp(-ab.rms_difference))
    assert compare({"p": 1.0, "q": 1.0}, {"p": 1.0, "q": 1.0}) is None  # < MIN_SHARED_FEATURES
    assert MIN_SHARED_FEATURES == 3
    # Missing values are skipped, not filled: only shared keys are compared.
    partial = compare({"p": 0.0, "q": 0.0, "r": 0.0, "s": 3.0}, {"p": 0.0, "q": 0.0, "r": 0.0})
    assert partial.shared == ("p", "q", "r") and partial.rms_difference == 0


def _pool() -> list[Counts]:
    return [
        batter("a0000001", runs=1000, balls=800, outs=20),  # target
        batter("a0000002", runs=1010, balls=805, outs=20),  # near-identical
        batter("a0000003", runs=600, balls=700, outs=25),
        batter("a0000004", runs=1500, balls=900, outs=15),
        batter("a0000005", runs=400, balls=500, outs=20),
        bowler("b0000001", runs=800, balls=1000, wickets=40),  # incompatible role
    ]


def test_find_similar_ranks_excludes_self_and_incompatible_roles() -> None:
    pool = _pool()
    out = find_similar(pool[0], pool, Profile.batting, SMALL, limit=10)
    ids = [n.counts.person_id for n in out.neighbours]
    assert out.eligible and "a0000001" not in ids
    assert "b0000001" not in ids  # bowlers are not in the batting pool
    assert ids[0] == "a0000002"
    assert out.pool_size == 5
    scores = [n.score.rms_difference for n in out.neighbours]
    assert scores == sorted(scores)
    first = out.neighbours[0]
    assert {m.key for m in first.metrics} == {f.key for f in BATTING_FEATURES}
    assert len(first.closest) == 2
    # Limit is respected.
    assert len(find_similar(pool[0], pool, Profile.batting, SMALL, limit=2).neighbours) == 2


def test_tiny_samples_cannot_appear_or_distort_standardisation() -> None:
    pool = _pool()
    freak = batter("a0000009", runs=300, balls=60, outs=1, innings=2)  # SR 500 in 2 innings
    base = find_similar(pool[0], pool, Profile.batting, SMALL, limit=10)
    with_freak = find_similar(pool[0], [*pool, freak], Profile.batting, SMALL, limit=10)
    assert "a0000009" not in [n.counts.person_id for n in with_freak.neighbours]
    assert [n.score.rms_difference for n in with_freak.neighbours] == [
        n.score.rms_difference for n in base.neighbours
    ]


def test_ineligible_target_returns_reasons_and_no_neighbours() -> None:
    pool = _pool()
    tiny = batter("a0000009", runs=30, balls=40, outs=1, innings=2)
    out = find_similar(tiny, [*pool, tiny], Profile.batting, SMALL, limit=10)
    assert not out.eligible and out.neighbours == []
    assert out.shortfalls and out.pool_size == 5


def test_identical_players_and_deterministic_ties() -> None:
    twin_a = batter("c0000002", runs=1000, balls=800, outs=20)
    twin_b = batter("c0000001", runs=1000, balls=800, outs=20)
    pool = [*_pool(), twin_a, twin_b]
    out = find_similar(pool[0], pool, Profile.batting, SMALL, limit=3)
    top = out.neighbours[:2]
    assert [n.counts.person_id for n in top] == ["c0000001", "c0000002"]  # tie -> by ID
    assert all(n.score.score == 100 for n in top)
    again = find_similar(pool[0], list(reversed(pool)), Profile.batting, SMALL, limit=3)
    assert [n.counts.person_id for n in again.neighbours] == [
        n.counts.person_id for n in out.neighbours
    ]


def test_allround_profile_uses_both_feature_sets() -> None:
    def allrounder(i: int) -> Counts:
        return Counts(
            person_id=f"d000000{i}",
            name=f"D{i}",
            matches=20,
            bat_innings=20 + i,
            bat_runs=500 + 50 * i,
            bat_balls=600 + 7 * i * i,
            bat_dismissals=15 + i,
            bat_fours=20 + 3 * i,
            bat_sixes=5 + i * i,
            bat_dots=200 + 11 * i,
            bowl_innings=20 + 2 * i,
            bowl_legal_balls=900 + 13 * i * i,
            bowl_runs=700 + 31 * i,
            bowl_wickets=20 + i,
            bowl_dots=400 + 17 * i,
        )

    pool = [allrounder(i) for i in range(1, 6)]
    out = find_similar(pool[0], pool, Profile.allround, SMALL, limit=5)
    assert out.eligible and len(out.neighbours) == 4
    assert len(out.neighbours[0].metrics) == 9


def test_default_profile_is_the_main_role_when_both_qualify() -> None:
    m = SMALL
    base = dict(
        person_id="e0000001",
        name="E",
        matches=30,
        bat_innings=30,
        bat_runs=300,
        bat_dismissals=20,
        bat_fours=20,
        bat_sixes=2,
        bat_dots=300,
        bowl_innings=30,
        bowl_runs=2000,
        bowl_wickets=60,
        bowl_dots=2000,
    )
    bowler_who_bats = Counts(**base, bat_balls=500, bowl_legal_balls=4000)
    batter_who_bowls = Counts(**base, bat_balls=5000, bowl_legal_balls=600)
    assert eligible_profiles(bowler_who_bats, m) == list(Profile)
    assert default_profile(bowler_who_bats, m) is Profile.bowling
    assert default_profile(batter_who_bowls, m) is Profile.batting
