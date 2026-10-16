"""Fielding credits (pure functions)."""

from collections.abc import Collection, Iterable

from app.services.stats.models import Ball, FieldingRecord


def fielding_record(
    balls: Iterable[Ball], player_id: str, *, include_super_overs: bool = False
) -> FieldingRecord:
    """Catches, stumpings and run-out involvements credited to ``player_id``.

    - ``caught``: each named fielder; ``caught and bowled``: the bowler (the source lists no
      fielder for these).
    - ``stumped``: the named fielder (normally the wicket-keeper).
    - ``run out``: every named fielder is credited with an involvement (the source does not say
      who threw and who broke the wicket, so direct hits cannot be separated).
    - Fielding while on the field as a substitute is counted in the ``*_as_substitute`` fields
      and NOT in the player's own totals, because it happened in a match they were not playing.
    """
    records = fielding_records(balls, {player_id}, include_super_overs=include_super_overs)
    return records.get(player_id, FieldingRecord())


def fielding_records(
    balls: Iterable[Ball],
    players: Collection[str] | None = None,
    *,
    include_super_overs: bool = False,
) -> dict[str, FieldingRecord]:
    """Fielding records for every credited player (or only ``players``), same rules as
    :func:`fielding_record`. Players with no fielding credit are absent from the result."""
    wanted = None if players is None else set(players)
    records: dict[str, FieldingRecord] = {}

    def record_for(person_id: str | None) -> FieldingRecord | None:
        if person_id is None or (wanted is not None and person_id not in wanted):
            return None
        if person_id not in records:
            records[person_id] = FieldingRecord()
        return records[person_id]

    for ball in balls:
        if ball.innings.is_super_over and not include_super_overs:
            continue
        for wicket in ball.wickets:
            if wicket.kind == "caught and bowled":
                record = record_for(ball.bowler_id)
                if record is not None:
                    record.catches += 1
                    record.caught_and_bowled += 1
                continue
            for fielder in wicket.fielders:
                record = record_for(fielder.person_id)
                if record is None:
                    continue
                sub = fielder.is_substitute
                if wicket.kind == "caught":
                    if sub:
                        record.catches_as_substitute += 1
                    else:
                        record.catches += 1
                elif wicket.kind == "stumped":
                    if sub:
                        record.stumpings_as_substitute += 1
                    else:
                        record.stumpings += 1
                elif wicket.kind == "run out":
                    if sub:
                        record.run_outs_as_substitute += 1
                    else:
                        record.run_out_involvements += 1
    return records
