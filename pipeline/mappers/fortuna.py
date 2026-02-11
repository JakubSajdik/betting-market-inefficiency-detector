from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import Any

from ..errors import ExtractorError
from ..models import NormalizedOdds
from ..utils import (
    assert_home_away_not_swapped,
    coerce_float_decimal,
    first_non_empty,
    normalize_1x2_market_name,
    normalize_selection,
    raw_hash_for_segment,
    split_home_away,
    utc_now,
)

logger = logging.getLogger("pipeline.extractor.fortuna")


def _add_fortuna_to_syspath() -> None:
    root = Path(__file__).resolve().parents[2]
    p = root / "fortuna-sk-scraper"
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def fetch_raw(
    *,
    sports: list[str] | None = None,
    cache_ttl_seconds: float = 0.0,
    timeout_seconds: float = 20.0,
) -> dict[str, Any]:
    """
    Fetch raw odds from the existing Fortuna scraper code, without starting HTTP.

    Returns the same dict payload the local API endpoint `/odds/prematch` returns.
    """
    _add_fortuna_to_syspath()
    from fortuna_scraper.api import FortunaService  # type: ignore

    svc = FortunaService(timeout_seconds=float(timeout_seconds))
    t0 = time.monotonic()
    try:
        try:
            raw = svc.fetch_prematch_odds(sports or ["football"], cache_ttl_seconds=cache_ttl_seconds)
        except Exception as exc:  # noqa: BLE001
            raise ExtractorError(book="fortuna", stage="fetch_raw", message=f"{type(exc).__name__}: {exc}") from exc
    finally:
        svc.close()

    dur_s = time.monotonic() - t0
    if not isinstance(raw, dict) or not isinstance(raw.get("records"), list):
        raise ExtractorError(book="fortuna", stage="fetch_raw", message=f"unexpected raw shape: {type(raw).__name__}")

    recs = [r for r in raw["records"] if isinstance(r, dict)]
    logger.info(
        "fetch_ok",
        extra={
            "book": "fortuna",
            "duration_seconds": round(dur_s, 3),
            "sports": sports or ["football"],
            "raw_records": len(recs),
        },
    )
    return raw


def _normalize_market(market: str) -> str:
    m = (market or "").strip()
    if not m:
        return "UNKNOWN"
    low0 = m.lower()
    # Fortuna uses Slovak labels for common markets.
    if ("vysledok" in low0 or "výsledok" in low0) and ("zapasu" in low0 or "zápasu" in low0):
        if "dvojtip" in low0:
            return "DC"
        return "1X2"
    m2 = normalize_1x2_market_name(m)
    if m2:
        m = m2

    low = m.lower()
    # Fortuna commonly uses Slovak "Počet gólov 2.5" for O/U totals.
    if "počet gólov" in low or "pocet golov" in low:
        import re

        mm = re.search(r"(\d+(?:[.,]\d+)?)", m)
        if mm:
            total = mm.group(1).replace(",", ".")
            return f"OU_{total}"

    if "over/under" in low or "over under" in low or low.startswith("ou"):
        # Try to extract a total (2.5, 3.0, ...)
        import re

        mm = re.search(r"(\d+(?:[.,]\d+)?)", m)
        if mm:
            total = mm.group(1).replace(",", ".")
            return f"OU_{total}"
        return "OU"

    return m


def map_raw(raw: Any, *, fetched_at_utc=None) -> list[NormalizedOdds]:
    fetched_at = fetched_at_utc or utc_now()

    # Shape A: payload from FortunaService.fetch_prematch_odds()
    if isinstance(raw, dict) and isinstance(raw.get("records"), list):
        out: list[NormalizedOdds] = []
        for r in raw["records"]:
            if not isinstance(r, dict):
                continue
            sport = str(r.get("sport") or "unknown")
            league = r.get("league")
            source_event_id = str(r.get("event_id") or "")
            source_market_id = first_non_empty([r.get("market_key"), r.get("marketKey")])
            event_name = r.get("event_name")

            home = first_non_empty([r.get("home_team"), r.get("homeTeam")])
            away = first_non_empty([r.get("away_team"), r.get("awayTeam")])
            if not home or not away:
                h2, a2 = split_home_away(str(event_name) if event_name else "")
                home = home or h2 or "UNKNOWN_HOME"
                away = away or a2 or "UNKNOWN_AWAY"
            else:
                assert_home_away_not_swapped(event_name=str(event_name) if event_name else None, home_raw=home, away_raw=away)

            market = _normalize_market(str(r.get("market") or "UNKNOWN"))
            selection = normalize_selection(str(r.get("selection") or "UNKNOWN")) or "UNKNOWN"

            odds = r.get("odds_decimal")
            # Validate odds coercion early to satisfy robustness constraint.
            odds_f = coerce_float_decimal(odds)
            # Upstreams occasionally emit odds=1.0 placeholders; skip instead of failing the whole run.
            if odds_f <= 1.0:
                continue

            out.append(
                NormalizedOdds.build(
                    book="fortuna",
                    sport=sport,
                    league=str(league) if league is not None else None,
                    source_event_id=source_event_id,
                    source_market_id=str(source_market_id) if source_market_id is not None else None,
                    event_name_raw=str(event_name) if event_name is not None else None,
                    home_raw=home,
                    away_raw=away,
                    start_time_utc=r.get("start_time_utc") or r.get("startTime"),
                    market=market,
                    selection=selection,
                    odds_decimal=odds_f,
                    fetched_at_utc=fetched_at,
                    raw_hash=raw_hash_for_segment(r.get("raw") if isinstance(r.get("raw"), dict) else r),
                )
            )
        return out

    # Shape B: older/simple sample structure (fortuna-sk-scraper/data/samples/sample_fortuna_v1.json)
    if isinstance(raw, dict) and isinstance(raw.get("events"), list):
        out2: list[NormalizedOdds] = []
        for ev in raw["events"]:
            if not isinstance(ev, dict):
                continue
            event_id = str(ev.get("id") or "")
            league = ev.get("league")
            event_name = ev.get("name")
            sport = str(ev.get("sport") or "football")

            home = None
            away = None
            parts = ev.get("participants") if isinstance(ev.get("participants"), dict) else {}
            if isinstance(parts, dict):
                home = first_non_empty([parts.get("home")])
                away = first_non_empty([parts.get("away")])
            if not home or not away:
                h2, a2 = split_home_away(str(event_name) if event_name else "")
                home = home or h2 or "UNKNOWN_HOME"
                away = away or a2 or "UNKNOWN_AWAY"
            else:
                assert_home_away_not_swapped(event_name=str(event_name) if event_name else None, home_raw=home, away_raw=away)

            for m in ev.get("markets") or []:
                if not isinstance(m, dict):
                    continue
                market_name = _normalize_market(str(m.get("key") or m.get("label") or "UNKNOWN"))
                market_id = first_non_empty([m.get("id"), m.get("market_id")])
                source_market_id = str(market_id) if market_id is not None else f"{event_id}:{market_name}"

                for sel in m.get("selections") or []:
                    if not isinstance(sel, dict):
                        continue
                    sel_name = normalize_selection(str(sel.get("name") or "UNKNOWN")) or "UNKNOWN"
                    odds = sel.get("odds")
                    odds_f = coerce_float_decimal(odds)
                    # Upstreams occasionally emit odds=1.0 placeholders; skip instead of failing the whole run.
                    if odds_f <= 1.0:
                        continue
                    out2.append(
                        NormalizedOdds.build(
                            book="fortuna",
                            sport=sport,
                            league=str(league) if league is not None else None,
                            source_event_id=event_id,
                            source_market_id=source_market_id,
                            event_name_raw=str(event_name) if event_name is not None else None,
                            home_raw=home,
                            away_raw=away,
                            start_time_utc=ev.get("startTime") or ev.get("start_time_utc"),
                            market=market_name,
                            selection=sel_name,
                            odds_decimal=odds_f,
                            fetched_at_utc=fetched_at,
                            raw_hash=raw_hash_for_segment({"event": ev.get("id"), "market": m, "selection": sel}),
                        )
                    )
        return out2

    raise ValueError(f"Unsupported Fortuna raw shape: {type(raw).__name__}")

