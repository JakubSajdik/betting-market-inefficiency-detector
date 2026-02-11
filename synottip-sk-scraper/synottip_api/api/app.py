from __future__ import annotations

import time
from typing import Optional

from cachetools import TTLCache
from fastapi import FastAPI, HTTPException, Query

from synottip_api.models import OddsRecord, utc_now_iso
from synottip_api.synottip.upstream import SynottipUpstream


app = FastAPI(title="Unofficial Synottip (sport.synottip.sk) API", version="0.1.0")

_upstream = SynottipUpstream()
_cache: TTLCache[str, object] = TTLCache(maxsize=32, ttl=3.0)
_last_upstream_call_s: float = 0.0


def _throttle(min_interval_s: float = 0.4) -> None:
    global _last_upstream_call_s
    now = time.time()
    if now - _last_upstream_call_s < min_interval_s:
        time.sleep(min_interval_s - (now - _last_upstream_call_s))
    _last_upstream_call_s = time.time()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "bookmaker": "synottip_sk"}


@app.get("/odds/prematch", response_model=list[OddsRecord])
def odds_prematch(
    sport: Optional[str] = Query(None, description="Currently only football is supported."),
    sports: Optional[str] = Query(None, description="CSV alias for sport (e.g. sports=football)."),
    cache: bool = Query(True, description="Enable short TTL cache (recommended)."),
    scraped_at_utc: Optional[str] = Query(None, description="Override scraped_at_utc for testing."),
) -> list[OddsRecord]:
    sport_q = (sports or sport or "football").strip().lower()
    if sport_q != "football":
        raise HTTPException(status_code=400, detail="Only sport=football is supported for now.")

    cache_key = f"prematch:{sport_q}"
    if cache and cache_key in _cache:
        return _cache[cache_key]  # type: ignore[return-value]

    try:
        _throttle()
        records = _upstream.fetch_prematch_football_odds(scraped_at_utc=scraped_at_utc or utc_now_iso())
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Upstream fetch failed: {e}") from e

    if cache:
        _cache[cache_key] = records
    return records

