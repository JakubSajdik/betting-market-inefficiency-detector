from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable

from .settings import settings


def _connect(*, path: Path, readonly: bool) -> sqlite3.Connection:
    # Read-only connections are enforced by SQLite when using URI mode=ro.
    if readonly:
        # Use a proper file:// URI (handles spaces on Windows).
        uri = f"{path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    else:
        conn = sqlite3.connect(str(path), check_same_thread=False)

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    if readonly:
        # Enforce read-only semantics even if a query tries to write.
        conn.execute("PRAGMA query_only=ON;")
    else:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def get_ro_conn() -> sqlite3.Connection:
    return _connect(path=settings.resolved_db_path(), readonly=True)


def try_create_indexes() -> list[str]:
    """
    Create a small set of indexes to keep read queries snappy.

    This is idempotent and does not rewrite table schemas, but it does require
    write access to the DB file. If that fails (read-only volume), we just
    return the error to surface in /health.
    """
    if not settings.odds_enable_indexes:
        return []

    db_path = settings.resolved_db_path()
    msgs: list[str] = []
    try:
        conn = _connect(path=db_path, readonly=False)
        try:
            stmts = [
                "CREATE INDEX IF NOT EXISTS idx_fetch_runs_book_started ON fetch_runs(book, started_at);",
                "CREATE INDEX IF NOT EXISTS idx_odds_snapshot_book_event_market_time ON odds_snapshot(book, source_event_id, market, fetched_at);",
                "CREATE INDEX IF NOT EXISTS idx_odds_snapshot_event_market_sel_time ON odds_snapshot(book, source_event_id, market, selection, fetched_at);",
                "CREATE INDEX IF NOT EXISTS idx_event_map_gid ON event_map(global_event_id);",
                "CREATE INDEX IF NOT EXISTS idx_event_map_book_event ON event_map(book, source_event_id);",
            ]
            for s in stmts:
                conn.execute(s)
            conn.commit()
        finally:
            conn.close()
    except Exception as e:  # pragma: no cover - varies by environment
        msgs.append(f"index_create_failed: {type(e).__name__}: {e}")
    return msgs


def fetch_all(conn: sqlite3.Connection, sql: str, params: Iterable[object] = ()) -> list[sqlite3.Row]:
    cur = conn.execute(sql, tuple(params))
    return list(cur.fetchall())


def fetch_one(conn: sqlite3.Connection, sql: str, params: Iterable[object] = ()) -> sqlite3.Row | None:
    cur = conn.execute(sql, tuple(params))
    return cur.fetchone()

