from __future__ import annotations

import hashlib
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .models import NormalizedOdds
from .utils import isoformat_z


DEFAULT_DB_PATH = Path("data") / "odds.db"


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fetch_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  book TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  duration_seconds REAL,
  status TEXT NOT NULL,
  error TEXT,
  raw_count INTEGER NOT NULL DEFAULT 0,
  normalized_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS raw_blobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  book TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  raw_json_text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS odds_snapshot (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  book TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  source_event_id TEXT NOT NULL,
  source_market_id TEXT,
  sport TEXT NOT NULL,
  league TEXT,
  home_raw TEXT NOT NULL,
  away_raw TEXT NOT NULL,
  home_norm TEXT,
  away_norm TEXT,
  start_time_utc TEXT NOT NULL,
  market TEXT NOT NULL,
  selection TEXT NOT NULL,
  odds_decimal REAL NOT NULL,
  raw_hash TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_raw_blobs_book_fetched_at ON raw_blobs(book, fetched_at);
CREATE INDEX IF NOT EXISTS idx_odds_snapshot_book_fetched_at ON odds_snapshot(book, fetched_at);
CREATE INDEX IF NOT EXISTS idx_odds_snapshot_source_event_id ON odds_snapshot(source_event_id);
CREATE INDEX IF NOT EXISTS idx_odds_snapshot_market ON odds_snapshot(market);
CREATE INDEX IF NOT EXISTS idx_fetch_runs_book_started_at ON fetch_runs(book, started_at);
"""


def _ensure_parent_dir(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)


def connect(db_path: Path | str = DEFAULT_DB_PATH, *, busy_timeout_ms: int = 15_000) -> sqlite3.Connection:
    p = Path(db_path)
    _ensure_parent_dir(p)
    conn = sqlite3.connect(str(p), timeout=max(1.0, float(busy_timeout_ms) / 1000.0))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)};")
    # WAL is safer for concurrent readers and reduces "database is locked" errors.
    # If the filesystem doesn't support it, SQLite silently falls back.
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    _migrate(conn)


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table});").fetchall()
    return {str(r[1]) for r in rows}


def _migrate(conn: sqlite3.Connection) -> None:
    # Lightweight migrations for additive columns.
    cols = _table_columns(conn, "odds_snapshot")
    if "home_norm" not in cols:
        conn.execute("ALTER TABLE odds_snapshot ADD COLUMN home_norm TEXT;")
    if "away_norm" not in cols:
        conn.execute("ALTER TABLE odds_snapshot ADD COLUMN away_norm TEXT;")

    cols_runs = _table_columns(conn, "fetch_runs")
    if "duration_seconds" not in cols_runs:
        conn.execute("ALTER TABLE fetch_runs ADD COLUMN duration_seconds REAL;")


def _truncate_text(s: str, *, max_chars: int) -> str:
    if len(s) <= max_chars:
        return s
    # Keep the marker stable and informative for debugging.
    digest = hashlib.sha1(s.encode("utf-8", errors="replace")).hexdigest()
    marker = f"\n...TRUNCATED original_len={len(s)} sha1={digest}...\n"
    keep = max(0, max_chars - len(marker))
    return s[:keep] + marker


@contextmanager
def transaction(conn: sqlite3.Connection):
    try:
        conn.execute("BEGIN;")
        yield
        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def insert_fetch_run_start(conn: sqlite3.Connection, *, book: str, started_at: datetime) -> int:
    cur = conn.execute(
        "INSERT INTO fetch_runs(book, started_at, status) VALUES (?, ?, ?)",
        (book, isoformat_z(started_at), "running"),
    )
    return int(cur.lastrowid)


def update_fetch_run_finish(
    conn: sqlite3.Connection,
    *,
    run_id: int,
    finished_at: datetime,
    duration_seconds: float | None,
    status: str,
    error: str | None,
    raw_count: int,
    normalized_count: int,
) -> None:
    conn.execute(
        """
        UPDATE fetch_runs
        SET finished_at = ?, duration_seconds = ?, status = ?, error = ?, raw_count = ?, normalized_count = ?
        WHERE id = ?
        """,
        (
            isoformat_z(finished_at),
            float(duration_seconds) if duration_seconds is not None else None,
            status,
            error,
            int(raw_count),
            int(normalized_count),
            int(run_id),
        ),
    )


def insert_raw_blob(
    conn: sqlite3.Connection,
    *,
    book: str,
    fetched_at: datetime,
    raw_json_text: str,
    max_chars: int = 2_000_000,
) -> int:
    cur = conn.execute(
        "INSERT INTO raw_blobs(book, fetched_at, raw_json_text) VALUES (?, ?, ?)",
        (book, isoformat_z(fetched_at), _truncate_text(raw_json_text, max_chars=int(max_chars))),
    )
    return int(cur.lastrowid)


def insert_odds_snapshot(conn: sqlite3.Connection, rows: Iterable[NormalizedOdds]) -> int:
    sql = """
    INSERT INTO odds_snapshot(
      book, fetched_at, source_event_id, source_market_id,
      sport, league, home_raw, away_raw, home_norm, away_norm, start_time_utc,
      market, selection, odds_decimal, raw_hash
    ) VALUES (
      :book, :fetched_at, :source_event_id, :source_market_id,
      :sport, :league, :home_raw, :away_raw, :home_norm, :away_norm, :start_time_utc,
      :market, :selection, :odds_decimal, :raw_hash
    )
    """
    batch = [r.as_sql_params() for r in rows]
    conn.executemany(sql, batch)
    return len(batch)


def count_raw_items(raw: Any) -> int:
    """
    Best-effort raw item count, used only for reporting.
    """
    if raw is None:
        return 0
    if isinstance(raw, list):
        return len(raw)
    if isinstance(raw, dict):
        if isinstance(raw.get("records"), list):
            return len(raw["records"])
        if isinstance(raw.get("odds"), list):
            return len(raw["odds"])
        if isinstance(raw.get("events"), list):
            # Count selections roughly.
            n = 0
            for ev in raw["events"]:
                if not isinstance(ev, dict):
                    continue
                for m in ev.get("markets") or []:
                    if isinstance(m, dict) and isinstance(m.get("selections"), list):
                        n += len(m["selections"])
            return n
    return 1

