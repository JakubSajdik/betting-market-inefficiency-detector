from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Iterable

from fortuna_scraper.models import OddsRecord

logger = logging.getLogger("fortuna.storage")

SCHEMA = """
CREATE TABLE IF NOT EXISTS odds (
    bookmaker TEXT NOT NULL,
    sport TEXT NOT NULL,
    league TEXT,
    event_name TEXT NOT NULL,
    start_time_utc TEXT NOT NULL,
    home_team TEXT,
    away_team TEXT,
    market TEXT NOT NULL,
    selection TEXT NOT NULL,
    odds_decimal REAL NOT NULL,
    source_url TEXT NOT NULL,
    event_id TEXT NOT NULL,
    market_key TEXT NOT NULL,
    scraped_at_utc TEXT NOT NULL,
    PRIMARY KEY (market_key)
);

CREATE INDEX IF NOT EXISTS idx_odds_event_id ON odds(event_id);
CREATE INDEX IF NOT EXISTS idx_odds_sport ON odds(sport);
"""


class Storage:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._ensure_db()

    def _ensure_db(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(SCHEMA)
            conn.commit()

    def upsert_records(self, records: Iterable[OddsRecord]) -> int:
        rows = [record.to_dict() for record in records]
        if not rows:
            return 0
        with sqlite3.connect(self.db_path) as conn:
            conn.executemany(
                """
                INSERT INTO odds (
                    bookmaker, sport, league, event_name, start_time_utc,
                    home_team, away_team, market, selection, odds_decimal,
                    source_url, event_id, market_key, scraped_at_utc
                ) VALUES (
                    :bookmaker, :sport, :league, :event_name, :start_time_utc,
                    :home_team, :away_team, :market, :selection, :odds_decimal,
                    :source_url, :event_id, :market_key, :scraped_at_utc
                )
                ON CONFLICT(market_key) DO UPDATE SET
                    odds_decimal=excluded.odds_decimal,
                    scraped_at_utc=excluded.scraped_at_utc,
                    start_time_utc=excluded.start_time_utc,
                    source_url=excluded.source_url
                """,
                rows,
            )
            conn.commit()
        return len(rows)


def export_jsonl(records: Iterable[OddsRecord], path: str) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")
    logger.info("jsonl_exported", extra={"path": str(output)})
