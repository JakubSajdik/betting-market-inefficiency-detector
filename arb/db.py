from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable


def connect(db_path: str | Path, *, busy_timeout_ms: int = 15_000) -> sqlite3.Connection:
    """
    Connect to the pipeline-produced SQLite DB.

    If `pipeline.storage.connect` exists we use it (safer pragmas + row_factory),
    but we never modify pipeline code.
    """
    try:
        from pipeline.storage import connect as pipeline_connect  # type: ignore

        conn = pipeline_connect(str(db_path), busy_timeout_ms=int(busy_timeout_ms))
    except Exception:
        conn = sqlite3.connect(str(db_path), timeout=max(1.0, float(busy_timeout_ms) / 1000.0))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)};")

    # Some SQLite features (e.g. window functions) depend on modern SQLite.
    conn.execute("PRAGMA recursive_triggers = ON;")
    return conn


def query_one(conn: sqlite3.Connection, sql: str, params: Iterable[object] = ()) -> sqlite3.Row | None:
    cur = conn.execute(sql, tuple(params))
    return cur.fetchone()


def query_all(conn: sqlite3.Connection, sql: str, params: Iterable[object] = ()) -> list[sqlite3.Row]:
    cur = conn.execute(sql, tuple(params))
    return list(cur.fetchall())

