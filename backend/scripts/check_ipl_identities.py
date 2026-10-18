"""Read-only identity checks for imported IPL players (run from ``backend/``).

    python scripts/check_ipl_identities.py

Players are keyed by the Cricsheet registry ID given inside each match file, so a player who
appears in both IPL and international matches has one ID. This script checks that:

1. every IPL squad member is a known person from the Cricsheet register;
2. no two people share an ESPNcricinfo ID (that would mean one player split into two IDs);
3. names shared by several people are reported, so that they can be told apart by ID;
4. players with both IPL and international matches are counted, with a few well-known
   examples printed for a manual check.

Exit code 1 if check 1 or 2 fails. Nothing is written.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import create_db_engine

EXAMPLES = ("V Kohli", "MS Dhoni", "RG Sharma", "JJ Bumrah", "AB de Villiers", "CH Gayle")

# Each query starts from the same CTE: the distinct people listed in IPL squads.
TOTAL = text(
    """WITH ipl AS (SELECT DISTINCT mp.person_id FROM match_players mp
                    JOIN matches m ON m.id = mp.match_id WHERE m.format = 'IPL')
       SELECT count(*) FROM ipl"""
)
NOT_IN_REGISTER = text(
    """WITH ipl AS (SELECT DISTINCT mp.person_id FROM match_players mp
                    JOIN matches m ON m.id = mp.match_id WHERE m.format = 'IPL')
       SELECT count(*) FROM ipl LEFT JOIN people pe ON pe.id = ipl.person_id
       WHERE pe.id IS NULL OR NOT pe.in_register"""
)
WITH_CRICINFO = text(
    """WITH ipl AS (SELECT DISTINCT mp.person_id FROM match_players mp
                    JOIN matches m ON m.id = mp.match_id WHERE m.format = 'IPL')
       SELECT count(DISTINCT pi.person_id) FROM person_identifiers pi
       JOIN ipl ON ipl.person_id = pi.person_id WHERE pi.source = 'cricinfo'"""
)
SHARED_CRICINFO = text(
    """WITH ipl AS (SELECT DISTINCT mp.person_id FROM match_players mp
                    JOIN matches m ON m.id = mp.match_id WHERE m.format = 'IPL')
       SELECT pi.external_id, array_agg(pi.person_id ORDER BY pi.person_id)
       FROM person_identifiers pi
       WHERE pi.source = 'cricinfo' AND pi.external_id IN (
           SELECT p2.external_id FROM person_identifiers p2
           JOIN ipl ON ipl.person_id = p2.person_id WHERE p2.source = 'cricinfo')
       GROUP BY pi.external_id HAVING count(DISTINCT pi.person_id) > 1"""
)
SHARED_NAMES = text(
    """WITH ipl AS (SELECT DISTINCT mp.person_id FROM match_players mp
                    JOIN matches m ON m.id = mp.match_id WHERE m.format = 'IPL')
       SELECT pe.name, array_agg(pe.id ORDER BY pe.id) FROM people pe
       WHERE pe.name IN (SELECT p.name FROM people p JOIN ipl ON ipl.person_id = p.id)
         AND EXISTS (SELECT 1 FROM match_players mp WHERE mp.person_id = pe.id)
       GROUP BY pe.name HAVING count(*) > 1 ORDER BY pe.name"""
)
ALSO_INTERNATIONAL = text(
    """WITH ipl AS (SELECT DISTINCT mp.person_id FROM match_players mp
                    JOIN matches m ON m.id = mp.match_id WHERE m.format = 'IPL')
       SELECT count(*) FROM ipl WHERE EXISTS (
           SELECT 1 FROM match_players mp JOIN matches m ON m.id = mp.match_id
           WHERE mp.person_id = ipl.person_id AND m.format <> 'IPL')"""
)
EXAMPLE_ROWS = text(
    """SELECT pe.name, pe.id, m.format, count(*) AS matches,
              (SELECT external_id FROM person_identifiers
               WHERE person_id = pe.id AND source = 'cricinfo') AS cricinfo
       FROM people pe JOIN match_players mp ON mp.person_id = pe.id
       JOIN matches m ON m.id = mp.match_id
       WHERE pe.name = ANY(:names)
       GROUP BY pe.name, pe.id, m.format ORDER BY pe.name, m.format"""
)


def main() -> int:
    engine = create_db_engine(get_settings())
    with engine.connect() as conn:
        total = conn.execute(TOTAL).scalar_one()
        unknown = conn.execute(NOT_IN_REGISTER).scalar_one()
        print(f"IPL players: {total}; not in the Cricsheet register: {unknown}")

        with_cricinfo = conn.execute(WITH_CRICINFO).scalar_one()
        dupes = conn.execute(SHARED_CRICINFO).all()
        print(
            f"IPL players with an ESPNcricinfo ID: {with_cricinfo}; "
            f"ESPNcricinfo IDs shared by several people: {len(dupes)}"
        )
        for external_id, ids in dupes:
            print(f"  cricinfo {external_id}: {', '.join(ids)}")

        shared = conn.execute(SHARED_NAMES).all()
        print(f"Scorecard names shared by several players (told apart by ID): {len(shared)}")
        for name, ids in shared:
            print(f"  {name}: {', '.join(ids)}")

        both = conn.execute(ALSO_INTERNATIONAL).scalar_one()
        print(f"IPL players who also have international matches: {both}; IPL only: {total - both}")

        print("Examples (one ID per player across formats):")
        for r in conn.execute(EXAMPLE_ROWS, {"names": list(EXAMPLES)}):
            print(f"  {r.name:<16} {r.id}  cricinfo {r.cricinfo}  {r.format:<5} {r.matches}")
    failed = unknown > 0 or bool(dupes)
    print("FAILED" if failed else "OK")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
