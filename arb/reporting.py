from __future__ import annotations

import json
import sqlite3


def load_event_summaries(conn: sqlite3.Connection, global_event_ids: list[str]) -> dict[str, dict[str, object]]:
    """
    Return minimal display info per global_event_id for printing.
    """
    if not global_event_ids:
        return {}
    q = ",".join(["?"] * len(global_event_ids))
    rows = conn.execute(
        f"""
        SELECT
          global_event_id,
          MIN(sport) AS sport,
          MIN(home_norm) AS home_norm,
          MIN(away_norm) AS away_norm,
          MIN(start_time_utc) AS start_time_utc,
          COUNT(DISTINCT book) AS books
        FROM event_map
        WHERE global_event_id IN ({q})
        GROUP BY global_event_id
        """,
        tuple(global_event_ids),
    ).fetchall()
    out: dict[str, dict[str, object]] = {}
    for r in rows:
        out[str(r["global_event_id"])] = {
            "sport": str(r["sport"]),
            "home_norm": str(r["home_norm"]),
            "away_norm": str(r["away_norm"]),
            "start_time_utc": str(r["start_time_utc"]),
            "books": int(r["books"]),
        }
    return out


def parse_json_field(s: str) -> object:
    return json.loads(s)

