from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from arb.schema import ensure_schema


@pytest.fixture()
def tmp_db(tmp_path: Path) -> sqlite3.Connection:
    """
    In-memory is tempting, but a file DB behaves closer to production (pragma defaults, etc).
    """
    p = tmp_path / "test.db"
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row

    # Minimal odds_snapshot schema needed by arb layer queries.
    conn.executescript(
        """
        CREATE TABLE odds_snapshot (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          book TEXT NOT NULL,
          fetched_at TEXT NOT NULL,
          source_event_id TEXT NOT NULL,
          source_market_id TEXT,
          sport TEXT NOT NULL,
          league TEXT,
          home_raw TEXT,
          away_raw TEXT,
          home_norm TEXT,
          away_norm TEXT,
          start_time_utc TEXT NOT NULL,
          market TEXT NOT NULL,
          selection TEXT NOT NULL,
          odds_decimal REAL,
          raw_hash TEXT
        );
        CREATE INDEX idx_odds_snapshot_book_fetched_at ON odds_snapshot(book, fetched_at);
        """
    )
    ensure_schema(conn)
    try:
        yield conn
    finally:
        conn.close()

