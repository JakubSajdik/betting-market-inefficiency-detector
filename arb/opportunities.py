from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from .arbitrage import Opportunity
from .util import SnapshotMode, isoformat_z, json_dumps_canonical, utc_now


@dataclass(frozen=True)
class InsertResult:
    inserted: int


def insert_opportunities(
    conn: sqlite3.Connection,
    opportunities: list[Opportunity],
    *,
    mode: SnapshotMode,
    detected_at_utc: str | None = None,
    status: str = "new",
) -> InsertResult:
    """
    Insert opportunities for the current run.

    v1: duplicates across runs are allowed (explicitly acceptable).
    """
    ts = detected_at_utc or isoformat_z(utc_now())
    snapshot_mode = mode.mode  # latest_per_book | since_minutes
    batch = []
    for o in opportunities:
        batch.append(
            (
                o.global_event_id,
                o.market,
                float(o.arb_percentage),
                json_dumps_canonical(o.books_used),
                json_dumps_canonical(o.odds_used),
                json_dumps_canonical(o.stakes),
                ts,
                snapshot_mode,
                str(status),
            )
        )

    conn.execute("BEGIN;")
    try:
        conn.executemany(
            """
            INSERT INTO opportunities(
              global_event_id, market, arb_percentage,
              books_used, odds_used, stakes,
              detected_at_utc, snapshot_mode, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            batch,
        )
        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise

    return InsertResult(inserted=len(batch))


def fetch_top_opportunities(conn: sqlite3.Connection, *, top: int = 5) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            """
            SELECT *
            FROM opportunities
            ORDER BY arb_percentage DESC, id DESC
            LIMIT ?
            """,
            (int(top),),
        ).fetchall()
    )

