"""Player comparison and batter-v-bowler matchups."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbConnection
from app.api.v1.common import (
    PLAYER_ID_PATTERN,
    InvalidFilter,
    api_format,
    applied_filters,
    coverage,
    player_ref,
    source,
)
from app.api.v1.params import (
    FormatName,
    Phase,
    StatsQuery,
    StatsQueryDep,
)
from app.core.errors import ApiError
from app.schemas.stats import (
    BattingStats,
    BowlingStats,
    ComparisonResponse,
    ComparisonSideOut,
    FieldingStats,
    MatchupBatting,
    MatchupBowling,
    MatchupDismissals,
    MatchupExtras,
    MatchupInningsOut,
    MatchupMatchOut,
    MatchupResponse,
    MatchupSample,
    MatchupStats,
    Sample,
    TeamRecordStats,
    TeamRef,
    VenueRef,
)
from app.services import catalog
from app.services.photos import photo_for
from app.services.stats import StatsFilter, StatsService
from app.services.stats import repository as repo
from app.services.stats.models import Matchup, MatchupFigures

router = APIRouter(tags=["comparison"])

PlayerParam = Annotated[str, Query(pattern=PLAYER_ID_PATTERN, description="Cricsheet person ID")]
SMALL_SAMPLE = 5

COMPARE_DESCRIPTION = """
Compare two players **under one shared set of filters**.

The filter parameters (`format`, `from`, `to`, `opponent`, `venue`, `innings`, `phase`) are given
once and applied identically to both players; there are no per-player filters, and unknown or
repeated parameters (e.g. `format_a`, or `format` twice) are rejected with 422. The applied
filters are echoed in `filters`. A single format is required (no cross-format comparisons).

Each side reports its `sample` (matches and innings that qualified) so that differences in
sample size are visible. A player with no qualifying data gets zero counts and `null` rates.
"""


@router.get(
    "/compare",
    response_model=ComparisonResponse,
    summary="Compare two players",
    description=COMPARE_DESCRIPTION,
)
def compare(
    conn: DbConnection,
    player_a: PlayerParam,
    player_b: PlayerParam,
    query: StatsQueryDep,
    phase: Annotated[Phase | None, Query(description="ODI/T20I/IPL phase applied to both")] = None,
) -> ComparisonResponse:
    return run_comparison(conn, player_a, player_b, query, phase)


def run_comparison(
    conn, player_a: str, player_b: str, query: StatsQuery, phase: Phase | None
) -> ComparisonResponse:
    """Shared by GET /compare and saved comparisons: one filter set for both players."""
    if query.format is None:
        raise ApiError(
            422,
            "format_required",
            "A single 'format' (test, odi, t20i or ipl) is required for comparisons.",
            [{"loc": ["query", "format"], "msg": "required"}],
        )
    if player_a == player_b:
        raise ApiError(422, "same_player", "Choose two different players to compare.")
    if phase is not None and query.format == FormatName.test:
        raise ApiError(
            422, "phase_not_available", "Phase comparisons are only defined for odi, t20i and ipl."
        )
    refs = [player_ref(conn, player_a), player_ref(conn, player_b)]
    filters = applied_filters(
        conn,
        format=query.format.value,
        date_from=query.match_dates[0],
        date_to=query.match_dates[1],
        opponent_id=query.opponent_id,
        venue_id=query.venue_id,
        innings=query.innings_number,
        phase=phase.value if phase else None,
        season=query.season,
    )
    shared: StatsFilter = query.to_filter()  # ONE filter object used for both players
    try:
        result = StatsService(conn).compare(
            (player_a, player_b), shared, phase.value if phase else None
        )
    except ValueError as exc:
        raise InvalidFilter(str(exc)) from None

    sides = [
        ComparisonSideOut(
            player=ref,
            photo=photo_for(ref.id),
            sample=Sample(
                matches=s.matches,
                batting_innings=s.batting_innings,
                bowling_innings=s.bowling_innings,
                first_match_date=s.first_match_date,
                last_match_date=s.last_match_date,
            ),
            batting=BattingStats.model_validate(s.batting),
            bowling=BowlingStats.model_validate(s.bowling),
            fielding=FieldingStats.model_validate(s.fielding) if s.fielding else None,
            team_record=TeamRecordStats.model_validate(s.team_record),
        )
        for ref, s in zip(refs, result.sides, strict=True)
    ]
    notes = []
    for side in sides:
        if side.sample.matches == 0:
            notes.append(f"{side.player.name} has no matches matching these filters.")
        elif (
            side.sample.batting_innings < SMALL_SAMPLE
            and side.sample.bowling_innings < SMALL_SAMPLE
        ):
            notes.append(
                f"{side.player.name} has a small sample "
                f"({side.sample.batting_innings} batting / "
                f"{side.sample.bowling_innings} bowling innings)."
            )
    if phase is not None:
        notes.append("Fielding is not phase-specific and is omitted for phase comparisons.")
    return ComparisonResponse(
        filters=filters, players=sides, notes=notes, coverage=coverage(conn), source=source()
    )


MATCHUP_DESCRIPTION = """
Batter v bowler: every delivery `bowler` bowled to `batter` while the batter was on strike, in
**one** format (`test`, `odi`, `t20i` or `ipl`; there is no combined option, so IPL is never
mixed with international matches). Super-over deliveries are never counted.

- `batting`: runs off the bat, balls faced (wides excluded), strike rate, 4s, 6s, dots.
- `bowling`: runs conceded (off the bat + wides + no-balls; byes, leg-byes and penalty runs are
  listed in `extras_not_charged`), legal balls, overs, economy, wickets, average, strike rate.
- `dismissals`: only dismissals credited to the bowler count (bowled, caught, caught and bowled,
  lbw, stumped, hit wicket). Other dismissals of the batter on these deliveries (e.g. run out)
  are listed in `not_credited` and are not wickets.
- `matches`: the same figures for each match (and each innings), newest first.

Filters: `from`/`to` (match start date) or `season` (IPL only), `opponent` (the batter's
opponent, i.e. the bowler's team), `venue`, `innings` and `phase` (ODI, T20I and IPL). Rates
are `null` when undefined. Two players who never met get zero counts, `null` rates and an empty
`matches` list.
"""
SMALL_MATCHUP_BALLS = 30


def _matchup_batting(f: MatchupFigures) -> MatchupBatting:
    return MatchupBatting(
        runs=f.runs,
        balls_faced=f.balls_faced,
        strike_rate=f.strike_rate,
        fours=f.fours,
        sixes=f.sixes,
        dots=f.dots,
        dot_ball_percentage=f.dot_ball_percentage,
        average=f.average,
    )


def _matchup_bowling(f: MatchupFigures) -> MatchupBowling:
    return MatchupBowling(
        deliveries=f.deliveries,
        legal_balls=f.legal_balls,
        overs=f.overs,
        runs_conceded=f.runs_conceded,
        wickets=f.dismissals,
        economy=f.economy,
        average=f.bowling_average,
        strike_rate=f.bowling_strike_rate,
        wides=f.wides,
        noballs=f.noballs,
        dots=f.bowler_dots,
        dot_ball_percentage=f.bowler_dot_ball_percentage,
        extras_not_charged=MatchupExtras(
            byes=f.byes, legbyes=f.legbyes, penalty_runs=f.penalty_runs
        ),
    )


def _matchup_dismissals(f: MatchupFigures) -> MatchupDismissals:
    return MatchupDismissals(
        credited_to_bowler=f.dismissals,
        by_kind=dict(sorted(f.dismissal_kinds.items())),
        not_credited=dict(sorted(f.other_dismissals.items())),
    )


def _matchup_matches(conn, m: Matchup) -> list[MatchupMatchOut]:
    """Per-match lines, newest first; names and match IDs come from three batch queries."""
    if not m.by_match:
        return []
    teams = catalog.team_names(
        conn, {x.batting_team_id for x in m.by_match} | {x.bowling_team_id for x in m.by_match}
    )
    venues = catalog.venue_names(conn, {x.venue_id for x in m.by_match})
    source_ids = repo.source_match_ids(conn, [x.match_id for x in m.by_match])
    return [
        MatchupMatchOut(
            match_id=source_ids[x.match_id],
            format=api_format(x.format),
            start_date=x.start_date,
            batting_team=TeamRef(id=x.batting_team_id, name=teams.get(x.batting_team_id, "")),
            bowling_team=TeamRef(id=x.bowling_team_id, name=teams.get(x.bowling_team_id, "")),
            venue=VenueRef(**venues[x.venue_id]) if x.venue_id in venues else None,
            batting=_matchup_batting(x),
            bowling=_matchup_bowling(x),
            dismissals=_matchup_dismissals(x),
            innings=[
                MatchupInningsOut(
                    innings_number=line.innings.innings_number,
                    batting=_matchup_batting(line),
                    bowling=_matchup_bowling(line),
                    dismissals=_matchup_dismissals(line),
                )
                for line in x.innings
            ],
        )
        for x in reversed(m.by_match)
    ]


@router.get(
    "/matchups",
    response_model=MatchupResponse,
    summary="Batter v bowler",
    description=MATCHUP_DESCRIPTION,
)
def matchup(
    conn: DbConnection,
    batter: PlayerParam,
    bowler: PlayerParam,
    query: StatsQueryDep,
    phase: Annotated[Phase | None, Query(description="ODI/T20I/IPL phase")] = None,
) -> MatchupResponse:
    if query.format is None:
        raise ApiError(
            422,
            "format_required",
            "A single 'format' (test, odi, t20i or ipl) is required for batter v bowler.",
            [{"loc": ["query", "format"], "msg": "required"}],
        )
    if batter == bowler:
        raise ApiError(422, "same_player", "Batter and bowler must be different players.")
    if phase is not None and query.format == FormatName.test:
        raise ApiError(
            422, "phase_not_available", "Phase filters are only defined for odi, t20i and ipl."
        )
    refs = player_ref(conn, batter), player_ref(conn, bowler)
    filters = applied_filters(
        conn,
        format=query.format.value,
        date_from=query.match_dates[0],
        date_to=query.match_dates[1],
        opponent_id=query.opponent_id,
        venue_id=query.venue_id,
        innings=query.innings_number,
        phase=phase.value if phase else None,
        season=query.season,
    )
    try:
        m = StatsService(conn).matchup(
            batter, bowler, query.to_filter(), phase.value if phase else None
        )
    except ValueError as exc:
        raise InvalidFilter(str(exc)) from None

    notes = []
    names = f"{refs[0].name} v {refs[1].name}"
    if m.deliveries == 0:
        notes.append(
            f"No deliveries from {refs[1].name} to {refs[0].name} match these filters "
            "in the imported data."
        )
    elif m.balls_faced < SMALL_MATCHUP_BALLS:
        notes.append(
            f"Small sample: {names} covers {m.balls_faced} balls faced, so rates can "
            "change a lot with a single delivery."
        )
    if m.super_over_deliveries_excluded:
        notes.append(
            f"{m.super_over_deliveries_excluded} super-over deliveries between them are "
            "not counted (super overs are excluded from all player statistics)."
        )
    if m.other_dismissals:
        notes.append(
            "Dismissals not credited to the bowler (e.g. run outs) are listed separately and "
            "are not counted as the bowler's wickets."
        )
    return MatchupResponse(
        batter=refs[0],
        bowler=refs[1],
        batter_photo=photo_for(batter),
        bowler_photo=photo_for(bowler),
        filters=filters,
        stats=MatchupStats.model_validate(m),
        sample=MatchupSample(
            matches=m.matches,
            innings=m.innings,
            balls_faced=m.balls_faced,
            deliveries=m.deliveries,
            first_match_date=m.first_match_date,
            last_match_date=m.last_match_date,
            super_over_deliveries_excluded=m.super_over_deliveries_excluded,
        ),
        batting=_matchup_batting(m),
        bowling=_matchup_bowling(m),
        dismissals=_matchup_dismissals(m),
        matches=_matchup_matches(conn, m),
        notes=notes,
        coverage=coverage(conn),
        source=source(),
    )
