"""Fielding credits (pure functions)."""

from collections.abc import Iterable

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
    record = FieldingRecord()
    for ball in balls:
        if ball.innings.is_super_over and not include_super_overs:
            continue
        for wicket in ball.wickets:
            if wicket.kind == "caught and bowled":
                if ball.bowler_id == player_id:
                    record.catches += 1
                    record.caught_and_bowled += 1
                continue
            for fielder in wicket.fielders:
                if fielder.person_id != player_id:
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
    return record
