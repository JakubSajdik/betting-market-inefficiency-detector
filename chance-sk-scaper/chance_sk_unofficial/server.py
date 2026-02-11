from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import FastAPI, HTTPException, Query

from .cache import TTLCache
from .chance_offer_api import ChanceOfferApi, SearchParams
from .http_client import UpstreamError


app = FastAPI(title="chance.sk unofficial API", version="0.1.0")

_odds_cache: TTLCache[list[dict]] = TTLCache(ttl_seconds=3.0)
_events_cache: TTLCache[list[dict]] = TTLCache(ttl_seconds=3.0)


@app.get("/health")
def health() -> dict:
    return {"ok": True, "ts_utc": datetime.now(tz=UTC).isoformat()}


@app.get("/events")
def events(
    sport: Literal["football"] = "football",
    days_ahead: int = Query(default=3, ge=1, le=14),
    max_matches: int = Query(default=60, ge=1, le=300),
    page_size: int = Query(default=80, ge=10, le=200),
) -> dict:
    cache_key = f"events:{sport}:{days_ahead}:{max_matches}:{page_size}"
    cached = _events_cache.get(cache_key)
    if cached is not None:
        return {"sport": sport, "cached": True, "events": cached}

    api = ChanceOfferApi()
    scraped_at = datetime.now(tz=UTC)
    params = SearchParams(days_ahead=days_ahead, page_size=page_size, max_matches=max_matches)
    try:
        ev = api.fetch_prematch_football_events(scraped_at_utc=scraped_at, params=params)
    except UpstreamError as e:
        raise HTTPException(status_code=502, detail={"error": "upstream_fetch_failed", "message": str(e)}) from e

    payload = [x.model_dump(mode="json") for x in ev]
    _events_cache.set(cache_key, payload)
    return {"sport": sport, "cached": False, "events": payload}


@app.get("/odds/prematch")
def odds_prematch(
    sport: Literal["football"] = "football",
    days_ahead: int = Query(default=3, ge=1, le=14),
    max_matches: int = Query(default=30, ge=1, le=120),
    page_size: int = Query(default=60, ge=10, le=200),
) -> dict:
    cache_key = f"odds_prematch:{sport}:{days_ahead}:{max_matches}:{page_size}"
    cached = _odds_cache.get(cache_key)
    if cached is not None:
        return {"sport": sport, "cached": True, "odds": cached}

    api = ChanceOfferApi()
    scraped_at = datetime.now(tz=UTC)
    params = SearchParams(days_ahead=days_ahead, page_size=page_size, max_matches=max_matches)
    try:
        odds = api.fetch_prematch_football_odds(scraped_at_utc=scraped_at, params=params)
    except UpstreamError as e:
        raise HTTPException(status_code=502, detail={"error": "upstream_fetch_failed", "message": str(e)}) from e

    payload = [x.model_dump(mode="json") for x in odds]
    _odds_cache.set(cache_key, payload)
    return {"sport": sport, "cached": False, "odds": payload}
