from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Migration:
    name: str
    path: Path


def _migrations_dir() -> Path:
    return Path(__file__).resolve().parent / "migrations"


def list_migrations() -> list[Migration]:
    """
    Returns migrations in the order they must be applied.
    """
    mig_dir = _migrations_dir()
    # Explicit list (paranoid, deterministic).
    return [
        Migration("001_create_event_map", mig_dir / "001_create_event_map.sql"),
        Migration("002_create_opportunities", mig_dir / "002_create_opportunities.sql"),
    ]


def ensure_schema(conn: sqlite3.Connection) -> None:
    """
    Idempotently creates/updates schema for the arb layer.

    We purposely avoid complex migration bookkeeping. For this project the migrations
    are strictly additive and safe to run every time.
    """
    for mig in list_migrations():
        sql = mig.path.read_text(encoding="utf-8")
        conn.executescript(sql)

