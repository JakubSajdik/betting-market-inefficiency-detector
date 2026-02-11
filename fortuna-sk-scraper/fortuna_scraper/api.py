from __future__ import annotations

import argparse
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query

from fortuna_scraper.http_client import HttpClient
from fortuna_scraper.offer_api import OfferApiClient

app = FastAPI(title="Fortuna (unofficial) odds API", version="0.1.0")


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_sports_csv(value: str) -> list[str]:
    sports = [s.strip() for s in (value or "").split(",") if s.strip()]
    if not sports:
        raise ValueError("No sports provided")
    return sports


class FortunaService:
    """
    Minimal service wrapper so the bot can fetch odds via HTTP.

    Uses Offer API endpoints (no Playwright). This is the most reliable path in
    this repo and avoids websocket/browser dependencies for a simple "give me
    live prematch odds now" API.
    """

    def __init__(self, timeout_seconds: float = 20.0) -> None:
        self._client = HttpClient(timeout=timeout_seconds)
        self._offer_api = OfferApiClient(self._client)

        # Tiny in-memory cache to avoid hammering endpoints if the bot calls
        # multiple times per second.
        self._cache_lock = threading.Lock()
        self._cache: dict[tuple[str, str], tuple[float, Any]] = {}

    def close(self) -> None:
        self._client.close()

    def fetch_prematch_odds(
        self,
        sports: list[str],
        *,
        cache_ttl_seconds: float = 3.0,
        scraped_at_utc: str | None = None,
    ) -> dict[str, Any]:
        scraped_at = scraped_at_utc or _now_utc_iso()
        all_records = []
        counts: dict[str, int] = {}

        for sport in sports:
            cache_key = (sport, "prematch")
            now_ts = datetime.now(timezone.utc).timestamp()

            with self._cache_lock:
                cached = self._cache.get(cache_key)
                if cached is not None:
                    cached_ts, cached_payload = cached
                    if (now_ts - cached_ts) <= cache_ttl_seconds:
                        payload = cached_payload
                    else:
                        payload = None
                else:
                    payload = None

            if payload is None:
                # This hits https://api.ifortuna.sk/offer/... endpoints.
                records = self._offer_api.fetch_prematch_records(sport, scraped_at)
                payload = records
                with self._cache_lock:
                    self._cache[cache_key] = (now_ts, payload)
            else:
                records = payload

            all_records.extend(records)
            counts[sport] = len(records)

        return {
            "bookmaker": "fortuna.sk",
            "time_filter": "prematch",
            "scraped_at_utc": scraped_at,
            "counts_by_sport": counts,
            "count": len(all_records),
            "records": [asdict(r) for r in all_records],
        }


_service: FortunaService | None = None
_service_lock = threading.Lock()


def get_service() -> FortunaService:
    global _service
    if _service is not None:
        return _service
    with _service_lock:
        if _service is None:
            _service = FortunaService()
        return _service


@app.on_event("shutdown")
def _shutdown() -> None:
    global _service
    if _service is not None:
        _service.close()
        _service = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/odds/prematch")
def odds_prematch(
    sports: str = Query(
        default="football",
        description="Comma-separated sports: football,hockey,basketball,tennis",
    ),
    cache_ttl_seconds: float = Query(default=3.0, ge=0.0, le=60.0),
) -> dict[str, Any]:
    try:
        sports_list = _parse_sports_csv(sports)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    svc = get_service()
    try:
        return svc.fetch_prematch_odds(
            sports_list,
            cache_ttl_seconds=cache_ttl_seconds,
        )
    except Exception as exc:
        # Keep the API surface simple for bot consumption.
        raise HTTPException(status_code=502, detail=f"Upstream fetch failed: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local Fortuna odds API server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    # Import here so normal imports (and unit tests) don't require uvicorn.
    import uvicorn

    uvicorn.run(
        "fortuna_scraper.api:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()

