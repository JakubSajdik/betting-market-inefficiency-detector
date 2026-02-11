from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass
class OddsRecord:
    bookmaker: str
    sport: str
    league: str | None
    event_name: str
    start_time_utc: str
    home_team: str | None
    away_team: str | None
    market: str
    selection: str
    odds_decimal: float
    source_url: str
    event_id: str
    market_key: str
    scraped_at_utc: str

    def to_dict(self) -> dict:
        return asdict(self)
