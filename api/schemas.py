from __future__ import annotations

from pydantic import BaseModel, Field


class HealthCounts(BaseModel):
    fetch_runs: int
    raw_blobs: int
    odds_snapshot: int
    event_map: int
    opportunities: int


class FetchRunSummary(BaseModel):
    id: int
    book: str
    started_at: str
    finished_at: str | None = None
    status: str
    raw_count: int
    normalized_count: int
    duration_seconds: float | None = None
    error: str | None = None


class BookStatus(BaseModel):
    book: str
    last_seen_at: str | None = None
    online: bool
    last_fetch_run: FetchRunSummary | None = None


class EventSummary(BaseModel):
    event_id: str = Field(..., description="Cross-book matched ID (global_event_id).")
    sport: str
    league: str | None = None
    home: str
    away: str
    kickoff_utc: str
    books_count: int
    books: list[str]
    last_update_utc: str


class OddsPoint(BaseModel):
    t: str
    v: float


class BookOdds(BaseModel):
    book: str
    fetched_at_utc: str | None = None
    selections: dict[str, float] = Field(default_factory=dict)
    movement: dict[str, list[OddsPoint]] | None = None


class BestSelection(BaseModel):
    selection: str
    odds_decimal: float
    book: str


class MarketMetric(BaseModel):
    label: str = Field(
        default="Market inefficiency indicator (educational monitoring metric)",
        description="Explicit monitoring-only label.",
    )
    implied_sum: float
    distance_to_arb: float = Field(..., description="0 means arbitrage (implied_sum <= 1).")
    is_arb: bool


class OddsResponse(BaseModel):
    event: EventSummary
    market: str
    outcomes: list[str]
    per_book: list[BookOdds]
    best: list[BestSelection]
    metric: MarketMetric


class NearArbRow(BaseModel):
    event_id: str
    market: str
    sport: str
    league: str | None = None
    home: str
    away: str
    kickoff_utc: str
    last_update_utc: str
    implied_sum: float
    distance_to_arb: float
    is_arb: bool
    best: list[BestSelection]
    note: str = "Monitoring metric only (no betting automation)."


class NearArbResponse(BaseModel):
    since_minutes: int
    limit: int
    rows: list[NearArbRow]

