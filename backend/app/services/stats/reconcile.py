"""Reconcile computed scorecards with the stored source records.

Checks (per innings unless noted):

- ``sql_total``: scorecard total == SQL SUM(runs_total) + penalty runs before/after the innings.
- ``sql_wickets``: scorecard wickets == SQL count of dismissals (excludes retired hurt/not out).
- ``batting_extras_total``: batters' runs + extras + innings penalty runs == total.
- ``bowling_total``: runs charged to bowlers + byes + leg-byes + delivery penalties + innings
  penalty runs == total.
- ``wicket_breakdown``: bowler-credited wickets + other dismissals == wickets == fall of wickets.
- ``balls``: batters' balls faced == non-wide deliveries; bowlers' legal balls == the
  innings' legal balls.
- ``target`` (match): in a limited-overs match without a result method (e.g. no D/L), the
  second innings target == first innings total + 1 (source field ``target.runs``). Only
  full-length chases are checked (target overs == 20 for T20I/IPL, 50 for ODI, and the match
  had a result).
- ``margin_runs`` (match): a win "by runs" without a method == winner's runs - loser's runs over
  regular innings (works for innings victories too).
- ``tie`` (match): a tie without a method has equal regular-innings totals.

Usage (read-only, uses DATABASE_URL): ``python -m app.services.stats.reconcile``
"""

import argparse
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, func, pool, select, text

from app.models import Match
from app.services.stats.rules import NOT_OUT_KINDS
from app.services.stats.scorecard import InningsScorecard
from app.services.stats.service import StatsService

MAX_EXAMPLES = 10
# Engine correctness: these must never fail.
INTERNAL_CHECKS = (
    "sql_total",
    "sql_wickets",
    "batting_extras_total",
    "bowling_total",
    "wicket_breakdown",
    "balls",
)
# Agreement between the ball-by-ball records and other source fields (targets, margins). A
# failure here is a discrepancy inside the source data, reported and never "corrected".
SOURCE_CHECKS = ("target", "margin_runs", "tie")


@dataclass
class CheckResult:
    checked: int = 0
    failed: int = 0
    examples: list[dict[str, Any]] = field(default_factory=list)

    def record(self, ok: bool, **context: Any) -> None:
        self.checked += 1
        if not ok:
            self.failed += 1
            if len(self.examples) < MAX_EXAMPLES:
                self.examples.append(context)


@dataclass
class ReconciliationReport:
    matches: int = 0
    innings: int = 0
    checks: dict[str, CheckResult] = field(default_factory=lambda: defaultdict(CheckResult))

    @property
    def ok(self) -> bool:
        """True when every internal check passes (source discrepancies are reported only)."""
        return all(self.checks[name].failed == 0 for name in INTERNAL_CHECKS if name in self.checks)

    def source_discrepancies(self) -> list[dict[str, Any]]:
        return [
            {"check": name, **example}
            for name in SOURCE_CHECKS
            if name in self.checks
            for example in self.checks[name].examples
        ]


_SQL_INNINGS = text(
    """
    SELECT i.id,
           coalesce(sum(d.runs_total), 0) AS runs,
           (SELECT count(*) FROM wickets w JOIN deliveries d2 ON d2.id = w.delivery_id
             WHERE d2.innings_id = i.id AND w.kind <> ALL(:not_out)) AS wickets,
           count(d.id) FILTER (WHERE d.wides = 0) AS faced
    FROM innings i LEFT JOIN deliveries d ON d.innings_id = i.id
    WHERE i.match_id = ANY(:mids)
    GROUP BY i.id
    """
)


def _check_innings(card: InningsScorecard, sql: dict, report: ReconciliationReport) -> None:
    c = report.checks
    where = {"match_id": card.match_id, "innings": card.innings_number}
    penalties = (card.penalty_runs_pre or 0) + (card.penalty_runs_post or 0)
    c["sql_total"].record(
        card.total == sql["runs"] + penalties, **where, card=card.total, sql=sql["runs"] + penalties
    )
    c["sql_wickets"].record(
        card.wickets == sql["wickets"], **where, card=card.wickets, sql=sql["wickets"]
    )
    batting_runs = sum(r.runs for r in card.batting)
    c["batting_extras_total"].record(
        batting_runs + card.extras_total + penalties == card.total, **where
    )
    bowler_runs = sum(r.runs_conceded for r in card.bowling)
    unattributed = card.extras.byes + card.extras.legbyes + card.extras.penalty + penalties
    c["bowling_total"].record(
        bowler_runs + unattributed == card.total,
        **where,
        bowlers=bowler_runs,
        unattributed=unattributed,
        total=card.total,
    )
    credited = sum(r.wickets for r in card.bowling)
    other = sum(1 for r in card.batting if not r.not_out and r.bowler_id is None)
    c["wicket_breakdown"].record(
        credited + other == card.wickets == len(card.fall_of_wickets),
        **where,
        credited=credited,
        other=other,
        wickets=card.wickets,
    )
    c["balls"].record(
        sum(r.balls_faced for r in card.batting) == sql["faced"]
        and sum(r.legal_balls for r in card.bowling) == card.legal_balls,
        **where,
    )


def _check_match(m, cards: list[InningsScorecard], report: ReconciliationReport) -> None:
    c = report.checks
    regular = [card for card in cards if not card.is_super_over]
    totals: dict[int, int] = defaultdict(int)
    for card in regular:
        totals[card.batting_team_id] += card.total
    limited = m.format in ("ODI", "T20I", "IPL")
    full_overs = {"ODI": 50, "T20I": 20, "IPL": 20}.get(m.format)
    chase = regular[1] if len(regular) >= 2 else None
    # Only full-length chases: a rain-revised target (fewer target overs) may have no recorded
    # method when the match then ended without a result.
    if (
        full_overs is not None
        and chase is not None
        and chase.target_runs
        and m.outcome_method is None
        and m.outcome_result != "no result"
        and chase.target_overs is not None
        and chase.target_overs >= full_overs
    ):
        c["target"].record(
            regular[1].target_runs == regular[0].total + 1,
            match_id=m.id,
            source_match_id=m.source_match_id,
            target=regular[1].target_runs,
            first=regular[0].total,
        )
    if m.outcome_by_runs is not None and m.outcome_method is None and m.outcome_winner_id:
        loser = m.team2_id if m.outcome_winner_id == m.team1_id else m.team1_id
        diff = totals[m.outcome_winner_id] - totals[loser]
        c["margin_runs"].record(
            diff == m.outcome_by_runs,
            match_id=m.id,
            source_match_id=m.source_match_id,
            diff=diff,
            margin=m.outcome_by_runs,
        )
    if m.outcome_result == "tie" and m.outcome_method is None and limited and len(regular) == 2:
        c["tie"].record(
            regular[0].total == regular[1].total,
            match_id=m.id,
            source_match_id=m.source_match_id,
            totals=[r.total for r in regular],
        )


def reconcile(
    conn: Connection, match_ids: list[int] | None = None, chunk: int = 100, fmt: str | None = None
) -> ReconciliationReport:
    if match_ids is None:
        stmt = select(Match.id).order_by(Match.id)
        if fmt:
            stmt = stmt.where(Match.format == fmt)
        match_ids = list(conn.execute(stmt).scalars())
    report = ReconciliationReport()
    service = StatsService(conn)
    for start in range(0, len(match_ids), chunk):
        ids = match_ids[start : start + chunk]
        cards_by_match = service.scorecards(ids)
        sql = {
            r.id: r._asdict()
            for r in conn.execute(_SQL_INNINGS, {"mids": ids, "not_out": sorted(NOT_OUT_KINDS)})
        }
        matches = conn.execute(select(Match.__table__).where(Match.id.in_(ids))).all()
        for m in matches:
            cards = cards_by_match.get(m.id, [])
            report.matches += 1
            for card in cards:
                report.innings += 1
                _check_innings(card, sql[card.innings_id], report)
            _check_match(m, cards, report)
    return report


def print_report(report: ReconciliationReport) -> None:
    print(f"Reconciled {report.matches} matches, {report.innings} innings")
    for title, names in (
        ("Internal consistency (must be 0 failures)", INTERNAL_CHECKS),
        ("Agreement with other source fields", SOURCE_CHECKS),
    ):
        print(title)
        for name in names:
            result = report.checks.get(name, CheckResult())
            status = "OK  " if result.failed == 0 else "FAIL" if name in INTERNAL_CHECKS else "DIFF"
            print(f"  {status} {name:<22} checked {result.checked:>6}  failed {result.failed}")
            for example in result.examples[:5]:
                print(f"         {example}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reconcile computed scorecards with source data")
    parser.add_argument("--format", choices=["TEST", "ODI", "T20I", "IPL"])
    args = parser.parse_args(argv)
    from app.core.config import get_settings

    settings = get_settings()
    if settings.database_url is None:
        print("error: DATABASE_URL is not set", file=sys.stderr)
        return 2
    engine: Engine = create_engine(
        settings.database_url.get_secret_value(), poolclass=pool.NullPool
    )
    with engine.connect() as conn:
        report = reconcile(conn, fmt=args.format)
        count = conn.execute(select(func.count()).select_from(Match)).scalar_one()
    print_report(report)
    print(f"(database holds {count} matches)")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
