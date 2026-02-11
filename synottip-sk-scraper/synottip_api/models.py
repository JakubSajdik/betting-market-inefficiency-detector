from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


BookmakerId = Literal["synottip_sk"]
SportId = Literal["football"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha1_hex(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8"), usedforsecurity=False).hexdigest()


class OddsRecord(BaseModel):
    bookmaker: BookmakerId = "synottip_sk"
    sport: SportId = "football"

    event_id: str = Field(..., description="Bookmaker fixture id (stable).")
    event_name: str
    league_name: Optional[str] = None
    start_time_utc: str = Field(..., description="UTC ISO-8601 timestamp.")

    market_name: str
    selection_name: str

    market_key: str = Field(..., description="Stable key for dedupe.")
    odds_decimal: float

    scraped_at_utc: str
    source_url: str

    raw: Optional[dict[str, Any]] = None

    @classmethod
    def build(
        cls,
        *,
        event_id: str,
        event_name: str,
        start_time_utc: str,
        league_name: Optional[str],
        market_name: str,
        selection_name: str,
        odds_decimal: float,
        scraped_at_utc: str,
        source_url: str,
        raw: Optional[dict[str, Any]] = None,
    ) -> "OddsRecord":
        market_key = sha1_hex(f"{event_id}|{market_name}|{selection_name}")
        return cls(
            event_id=event_id,
            event_name=event_name,
            league_name=league_name,
            start_time_utc=start_time_utc,
            market_name=market_name,
            selection_name=selection_name,
            market_key=market_key,
            odds_decimal=float(odds_decimal),
            scraped_at_utc=scraped_at_utc,
            source_url=source_url,
            raw=raw,
        )


class EventRecord(BaseModel):
    bookmaker: BookmakerId = "synottip_sk"
    sport: SportId = "football"

    event_id: str
    event_name: str
    league_name: Optional[str] = None
    start_time_utc: str

