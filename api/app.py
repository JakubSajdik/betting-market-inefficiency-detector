from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from .db import get_ro_conn, try_create_indexes
from .markets import MARKETS
from .schemas import (
    BookStatus,
    EventSummary,
    NearArbResponse,
    OddsResponse,
)
from .service import books as svc_books
from .service import events as svc_events
from .service import get_counts, latest_fetch_runs, near_arbs as svc_near_arbs, odds_for_event_market
from .settings import settings


_index_warnings: list[str] = []


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _index_warnings
    _index_warnings = try_create_indexes()
    yield


app = FastAPI(
    title="Odds Intelligence & Market Monitoring API",
    version="0.1.0",
    description=(
        "Read-only analytics API over an offline SQLite odds store. "
        "Educational/engineering use only (no betting automation)."
    ),
    lifespan=lifespan,
)


@app.get("/health", tags=["health"])
def health():
    """
    Basic service + DB connectivity check, plus lightweight operational stats.
    """
    try:
        conn = get_ro_conn()
        try:
            counts = get_counts(conn)
            runs = latest_fetch_runs(conn)
            return {
                "ok": True,
                "db_path": str(settings.resolved_db_path()),
                "counts": counts.model_dump(),
                "latest_fetch_runs": {k: v.model_dump() for k, v in runs.items()},
                "index_warnings": _index_warnings,
            }
        finally:
            conn.close()
    except sqlite3.OperationalError as e:
        return JSONResponse(status_code=503, content={"ok": False, "error": str(e)})


@app.get("/books", response_model=list[BookStatus], tags=["books"])
def books():
    """
    List books present in the DB with last-seen timestamps and a simple online/offline status.
    """
    conn = get_ro_conn()
    try:
        return svc_books(conn, online_within_minutes=settings.odds_book_online_within_minutes)
    finally:
        conn.close()


@app.get("/events", response_model=list[EventSummary], tags=["events"])
def events(
    since_minutes: int = Query(240, ge=1, le=7 * 24 * 60, description="Lookback window for recent updates."),
):
    """
    Matched event list (global_event_id) for the requested time window.
    """
    conn = get_ro_conn()
    try:
        return svc_events(conn, since_minutes=since_minutes)
    finally:
        conn.close()


@app.get("/odds", response_model=OddsResponse, tags=["odds"])
def odds(
    event_id: str = Query(..., description="global_event_id from /events"),
    market: Literal["1X2", "OU_2.5"] = Query(..., description="Canonical market identifier"),
    sparkline_points: int = Query(0, ge=0, le=60, description="If >0, include movement points per selection."),
):
    """
    Per-book odds for an event and market, with best-price highlighting and a monitoring metric.
    """
    conn = get_ro_conn()
    try:
        resp = odds_for_event_market(conn, event_id=event_id, market=market, sparkline_points=sparkline_points)
        if not resp:
            raise HTTPException(status_code=404, detail="event/market not found")
        return resp
    finally:
        conn.close()


@app.get("/best", tags=["best"])
def best(
    since_minutes: int = Query(240, ge=1, le=7 * 24 * 60),
):
    """
    Convenience endpoint returning the same computed rows as /near_arbs, without limiting to the top N.

    This is useful for showing "best price by selection" across the active event window.
    """
    conn = get_ro_conn()
    try:
        # Reuse the near-arb computation, but return all rows.
        resp = svc_near_arbs(conn, since_minutes=since_minutes, limit=10_000)
        return {
            "since_minutes": resp.since_minutes,
            "rows": [r.model_dump() for r in resp.rows],
            "markets_supported": sorted(MARKETS.keys()),
        }
    finally:
        conn.close()


@app.get("/near_arbs", response_model=NearArbResponse, tags=["near-arb"])
def near_arbs(
    since_minutes: int = Query(240, ge=1, le=7 * 24 * 60, description="Lookback window."),
    limit: int = Query(25, ge=1, le=200, description="Leaderboard size."),
):
    """
    "Near-arbitrage distance" leaderboard.

    - implied_sum = sum(1 / best_odds_per_outcome)
    - distance_to_arb = max(0, implied_sum - 1)
    - 0 means arbitrage (implied_sum <= 1)

    Explicitly a monitoring metric (educational), not an automation feature.
    """
    conn = get_ro_conn()
    try:
        return svc_near_arbs(conn, since_minutes=since_minutes, limit=limit)
    finally:
        conn.close()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("api.app:app", host="0.0.0.0", port=8000, reload=True)

