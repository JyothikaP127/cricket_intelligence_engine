"""Cricket statistics engine.

Layers:
- ``rules`` / ``models``: scoring rules and plain data types (no I/O);
- ``batting``, ``bowling``, ``fielding``, ``scorecard``, ``aggregate``: pure calculations on
  ``Ball`` records, unit-tested with hand-built deliveries;
- ``repository``: read-only SQL that loads only the deliveries a calculation needs;
- ``service``: ``StatsService`` combining the two; ``reconcile``: consistency checks against the
  stored source records.

Definitions: docs/statistics-definitions.md.
"""

from app.services.stats.repository import StatsFilter
from app.services.stats.service import MatchNotFound, PlayerNotFound, StatsService

__all__ = ["MatchNotFound", "PlayerNotFound", "StatsFilter", "StatsService"]
