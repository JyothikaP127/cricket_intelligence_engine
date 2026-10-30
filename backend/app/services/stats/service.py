"""Statistics service: loads data through ``repository`` and calculates with the pure modules.

All results use stable Cricsheet person IDs; display names are provided separately in
``names`` maps. Formats are never mixed unless a ``StatsFilter`` sets ``combine_formats``.
"""

from collections.abc import Hashable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import Connection, select

from app.ingest.sources import ATTRIBUTION, INTERNATIONAL_FORMATS, MatchFormat
from app.models import Match
from app.services.stats import repository as repo
from app.services.stats.aggregate import (
    matchup,
    phase_splits,
    recent_form,
    split_batting,
    split_bowling,
    team_record,
)
from app.services.stats.batting import batting_innings, summarise_batting
from app.services.stats.bowling import bowling_innings, summarise_bowling
from app.services.stats.fielding import fielding_record
from app.services.stats.models import (
    BattingInnings,
    BattingSummary,
    BowlingInnings,
    BowlingSummary,
    FieldingRecord,
    MatchPerformance,
    Matchup,
    Serializable,
    TeamRecord,
)
from app.services.stats.repository import StatsFilter
from app.services.stats.scorecard import InningsScorecard, innings_scorecard

SPLIT_KEYS = ("opponent", "venue", "innings_number", "year", "phase")


class PlayerNotFound(LookupError):
    pass


class MatchNotFound(LookupError):
    pass


@dataclass(slots=True)
class PlayerStats(Serializable):
    player_id: str
    name: str
    filter: dict[str, Any]
    matches: int
    first_match_date: date | None  # coverage of the matches counted
    last_match_date: date | None
    batting: BattingSummary
    bowling: BowlingSummary
    fielding: FieldingRecord
    team_record: TeamRecord
    source: str = ATTRIBUTION


@dataclass(slots=True)
class SplitRow(Serializable):
    key: Hashable
    batting: BattingSummary
    bowling: BowlingSummary


@dataclass(slots=True)
class PlayerSplits(Serializable):
    player_id: str
    by: str
    filter: dict[str, Any]
    available: bool
    note: str | None
    rows: list[SplitRow] = field(default_factory=list)


@dataclass(slots=True)
class HeadToHead(Serializable):
    """A player's individual record against one opponent team, plus (separately) the results
    of the player's team in those matches."""

    player_id: str
    opponent_id: int
    filter: dict[str, Any]
    matches: int
    batting: BattingSummary
    bowling: BowlingSummary
    team_record: TeamRecord


@dataclass(slots=True)
class MatchSummary(Serializable):
    match_id: int
    source_match_id: str
    format: str
    start_date: date
    end_date: date
    team1_id: int
    team2_id: int
    venue_id: int | None
    venue_name: str | None
    city: str | None
    outcome_winner_id: int | None
    outcome_result: str | None
    outcome_by_runs: int | None
    outcome_by_wickets: int | None
    outcome_by_innings: bool | None
    outcome_method: str | None
    innings: list[InningsScorecard]
    names: dict[str, str]
    source: str = ATTRIBUTION


@dataclass(slots=True)
class ComparisonSide(Serializable):
    player_id: str
    name: str
    matches: int  # appearances matching the shared filters
    batting_innings: int
    bowling_innings: int
    first_match_date: date | None
    last_match_date: date | None
    batting: BattingSummary
    bowling: BowlingSummary
    fielding: FieldingRecord | None  # None when a phase filter is applied (not phase-specific)
    team_record: TeamRecord


@dataclass(slots=True)
class Comparison(Serializable):
    filter: dict[str, Any]
    phase: str | None
    sides: list[ComparisonSide]
    source: str = ATTRIBUTION


class StatsService:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    # --- helpers -----------------------------------------------------------------------------

    def _person_name(self, player_id: str) -> str:
        person = repo.get_person(self.conn, player_id)
        if person is None:
            raise PlayerNotFound(player_id)
        return person.unique_name or person.name

    def _lines(
        self, player_id: str, flt: StatsFilter
    ) -> tuple[list, list[BattingInnings], list[BowlingInnings]]:
        balls = repo.player_balls(self.conn, player_id, flt)
        batting = batting_innings(balls, {player_id})
        bowling = bowling_innings(balls, {player_id})
        if flt.opponent_id is not None:  # the opponent is the fielding side when batting
            batting = [b for b in batting if b.innings.bowling_team_id == flt.opponent_id]
            bowling = [b for b in bowling if b.innings.batting_team_id == flt.opponent_id]
        return balls, batting, bowling

    # --- player statistics -------------------------------------------------------------------

    def player_stats(self, player_id: str, flt: StatsFilter) -> PlayerStats:
        name = self._person_name(player_id)
        apps = repo.appearances(self.conn, player_id, flt)
        balls, batting, bowling = self._lines(player_id, flt)
        if flt.opponent_id is not None:
            balls = [
                b
                for b in balls
                if flt.opponent_id in (b.innings.batting_team_id, b.innings.bowling_team_id)
            ]
        if flt.innings_number is not None:
            # Matches/team results are per match; with an innings filter only matches in which
            # the player batted or bowled in that innings are counted.
            played = {line.innings.match_id for line in [*batting, *bowling]}
            apps = [a for a in apps if a.match_id in played]
        return PlayerStats(
            player_id=player_id,
            name=name,
            filter=flt.describe(),
            matches=len(apps),
            first_match_date=apps[0].start_date if apps else None,
            last_match_date=apps[-1].start_date if apps else None,
            batting=summarise_batting(batting),
            bowling=summarise_bowling(bowling),
            fielding=fielding_record(balls, player_id),
            team_record=team_record(apps),
        )

    def player_stats_by_format(self, player_id: str, **filters: Any) -> dict[str, PlayerStats]:
        """Separate statistics for each international format (never mixed). IPL is not
        included: it is only returned when requested explicitly with ``format=IPL``."""
        return {
            str(fmt): self.player_stats(player_id, StatsFilter(format=fmt, **filters))
            for fmt in INTERNATIONAL_FORMATS
        }

    def batting_innings(self, player_id: str, flt: StatsFilter) -> list[BattingInnings]:
        self._person_name(player_id)
        return self._lines(player_id, flt)[1]

    def bowling_innings(self, player_id: str, flt: StatsFilter) -> list[BowlingInnings]:
        self._person_name(player_id)
        return self._lines(player_id, flt)[2]

    def splits(self, player_id: str, flt: StatsFilter, by: str) -> PlayerSplits:
        if by not in SPLIT_KEYS:
            raise ValueError(f"split must be one of {', '.join(SPLIT_KEYS)}")
        self._person_name(player_id)
        balls, batting, bowling = self._lines(player_id, flt)
        if by == "phase":
            if flt.combine_formats or flt.format == MatchFormat.TEST:
                return PlayerSplits(
                    player_id,
                    by,
                    flt.describe(),
                    False,
                    "Phase splits are only defined for a single limited-overs "
                    "format (ODI, T20I or IPL).",
                )
            if flt.opponent_id is not None:
                balls = [
                    b
                    for b in balls
                    if flt.opponent_id in (b.innings.batting_team_id, b.innings.bowling_team_id)
                ]
            rows = [
                SplitRow(phase, bat, bowl)
                for phase, (bat, bowl) in phase_splits(balls, player_id).items()
            ]
            return PlayerSplits(player_id, by, flt.describe(), True, None, rows)
        bat = split_batting(batting, by)
        bowl = split_bowling(bowling, by)
        keys = sorted(set(bat) | set(bowl), key=lambda k: (k is None, k))
        rows = [
            SplitRow(k, bat.get(k, BattingSummary()), bowl.get(k, BowlingSummary())) for k in keys
        ]
        note = "Venue is unknown (NULL) for some matches." if None in keys else None
        return PlayerSplits(player_id, by, flt.describe(), True, note, rows)

    def recent_form(
        self, player_id: str, fmt: MatchFormat, limit: int = 10, **filters: Any
    ) -> list[MatchPerformance]:
        self._person_name(player_id)
        flt = StatsFilter(format=fmt, **filters)
        apps = repo.appearances(self.conn, player_id, flt)[-limit:] if limit > 0 else []
        if not apps:
            return []
        window = StatsFilter(
            format=fmt,
            date_from=apps[0].start_date,
            date_to=apps[-1].start_date,
            opponent_id=flt.opponent_id,
            venue_id=flt.venue_id,
        )
        _, batting, bowling = self._lines(player_id, window)
        return recent_form(apps, batting, bowling, limit)

    def head_to_head(self, player_id: str, opponent_id: int, flt: StatsFilter) -> HeadToHead:
        scoped = StatsFilter(
            format=flt.format,
            date_from=flt.date_from,
            date_to=flt.date_to,
            opponent_id=opponent_id,
            venue_id=flt.venue_id,
            innings_number=flt.innings_number,
            combine_formats=flt.combine_formats,
        )
        stats = self.player_stats(player_id, scoped)
        return HeadToHead(
            player_id,
            opponent_id,
            scoped.describe(),
            stats.matches,
            stats.batting,
            stats.bowling,
            stats.team_record,
        )

    def matchup(
        self, batter_id: str, bowler_id: str, flt: StatsFilter, phase: str | None = None
    ) -> Matchup:
        """Batter v bowler in ONE format. Only the deliveries between the two are loaded (found
        through the batter and bowler indexes). ``flt.opponent_id`` is the batter's opponent,
        i.e. the bowling side (as for batting statistics)."""
        if flt.combine_formats:
            raise ValueError("batter v bowler requires a single format")
        if phase is not None and flt.format == MatchFormat.TEST:
            raise ValueError("phase filters are only defined for ODI, T20I and IPL")
        if batter_id == bowler_id:
            raise ValueError("batter and bowler must be different players")
        self._person_name(batter_id)
        self._person_name(bowler_id)
        balls = repo.matchup_balls(self.conn, batter_id, bowler_id, flt)
        if flt.opponent_id is not None:
            balls = [b for b in balls if b.innings.bowling_team_id == flt.opponent_id]
        return matchup(balls, batter_id, bowler_id, phase)

    def match_history(
        self,
        player_id: str,
        flt: StatsFilter,
        *,
        limit: int,
        offset: int,
        newest_first: bool = True,
    ) -> tuple[list[MatchPerformance], int]:
        """One page of the player's matches with their performances; total count of matches.

        Deliveries are loaded only for the matches on the requested page.
        """
        self._person_name(player_id)
        apps = repo.appearances(self.conn, player_id, flt)
        total = len(apps)
        ordered = apps[::-1] if newest_first else apps
        window = ordered[offset : offset + limit]
        if not window:
            return [], total
        balls = repo.player_balls(self.conn, player_id, flt, [a.match_id for a in window])
        batting = batting_innings(balls, {player_id})
        bowling = bowling_innings(balls, {player_id})
        if flt.opponent_id is not None:
            batting = [b for b in batting if b.innings.bowling_team_id == flt.opponent_id]
            bowling = [b for b in bowling if b.innings.batting_team_id == flt.opponent_id]
        by_id = {p.match_id: p for p in recent_form(window, batting, bowling, len(window))}
        return [by_id[a.match_id] for a in window], total

    def compare(
        self, player_ids: tuple[str, str], flt: StatsFilter, phase: str | None = None
    ) -> Comparison:
        """Compare two players under ONE shared filter object (identical format, dates,
        opponent, venue, innings and phase for both)."""
        if flt.combine_formats:
            raise ValueError("comparisons require a single format")
        if phase is not None and flt.format == MatchFormat.TEST:
            raise ValueError("phase comparisons are only defined for ODI, T20I and IPL")
        if player_ids[0] == player_ids[1]:
            raise ValueError("choose two different players to compare")
        for pid in player_ids:  # 404 before any statistics work
            self._person_name(pid)
        return Comparison(
            flt.describe(), phase, [self._comparison_side(p, flt, phase) for p in player_ids]
        )

    def _comparison_side(
        self, player_id: str, flt: StatsFilter, phase: str | None
    ) -> ComparisonSide:
        if phase is None:
            stats = self.player_stats(player_id, flt)
            name, matches, first, last = (
                stats.name,
                stats.matches,
                stats.first_match_date,
                stats.last_match_date,
            )
            batting, bowling, fielding, record = (
                stats.batting,
                stats.bowling,
                stats.fielding,
                stats.team_record,
            )
        else:
            # One delivery load for the phase split; appearances give matches and team results.
            name = self._person_name(player_id)
            apps = repo.appearances(self.conn, player_id, flt)
            row = next(r for r in self.splits(player_id, flt, "phase").rows if r.key == phase)
            matches = len(apps)
            first = apps[0].start_date if apps else None
            last = apps[-1].start_date if apps else None
            batting, bowling, fielding, record = row.batting, row.bowling, None, team_record(apps)
        return ComparisonSide(
            player_id=player_id,
            name=name,
            matches=matches,
            batting_innings=batting.innings,
            bowling_innings=bowling.innings,
            first_match_date=first,
            last_match_date=last,
            batting=batting,
            bowling=bowling,
            fielding=fielding,
            team_record=record,
        )

    # --- matches -----------------------------------------------------------------------------

    def match_summary(self, match_id: int) -> MatchSummary:
        m = self.conn.execute(select(Match.__table__).where(Match.id == match_id)).one_or_none()
        if m is None:
            raise MatchNotFound(match_id)
        cards = self.scorecards([match_id])[match_id]
        people = {
            pid
            for card in cards
            for pid in [
                *(r.player_id for r in card.batting),
                *(r.player_id for r in card.bowling),
                *card.did_not_bat,
                # Fielders can be substitutes who are in neither squad.
                *(f for r in card.batting for f in r.fielder_ids if f),
            ]
        }
        return MatchSummary(
            match_id=m.id,
            source_match_id=m.source_match_id,
            format=m.format,
            start_date=m.start_date,
            end_date=m.end_date,
            team1_id=m.team1_id,
            team2_id=m.team2_id,
            venue_id=m.venue_id,
            venue_name=m.venue_name,
            city=m.city,
            outcome_winner_id=m.outcome_winner_id,
            outcome_result=m.outcome_result,
            outcome_by_runs=m.outcome_by_runs,
            outcome_by_wickets=m.outcome_by_wickets,
            outcome_by_innings=m.outcome_by_innings,
            outcome_method=m.outcome_method,
            innings=cards,
            names=repo.names_for(self.conn, people),
        )

    def scorecards(self, match_ids: list[int]) -> dict[int, list[InningsScorecard]]:
        """Scorecards for many matches with a fixed number of queries."""
        innings = repo.match_innings(self.conn, match_ids)
        squads = repo.match_squads(self.conn, match_ids)
        balls_by_innings: dict[int, list] = {}
        for ball in repo.match_balls(self.conn, match_ids):
            balls_by_innings.setdefault(ball.innings.innings_id, []).append(ball)
        return {
            mid: [
                innings_scorecard(
                    info,
                    balls_by_innings.get(info.innings_id, []),
                    squads.get((mid, info.batting_team_id)),
                )
                for info in innings.get(mid, [])
            ]
            for mid in match_ids
        }
