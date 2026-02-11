from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class OddsRecord(BaseModel):
    bookmaker: str = "chance.sk"
    sport: Literal["football"] = "football"

    scraped_at_utc: datetime

    event_id: str
    event_name: str | None = None
    competition_id: str | None = None
    competition_name: str | None = None
    starts_at_utc: datetime | None = None

    market_name: str
    selection_name: str
    odds_decimal: float

    market_key: str = Field(
        description="Stable key: hash(event_id + market + selection)."
    )

    source_url: str | None = None
    raw: dict[str, Any] | None = Field(default=None, description="Raw upstream fragment.")


class EventRecord(BaseModel):
    bookmaker: str = "chance.sk"
    sport: Literal["football"] = "football"

    scraped_at_utc: datetime
    event_id: str
    event_name: str | None = None
    competition_id: str | None = None
    competition_name: str | None = None
    starts_at_utc: datetime | None = None
    source_url: str | None = None
