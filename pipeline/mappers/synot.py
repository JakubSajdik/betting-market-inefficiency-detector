from __future__ import annotations

from collections import Counter
import logging
import sys
import time
from pathlib import Path
from typing import Any

from ..errors import ExtractorError
from ..models import NormalizedOdds
from ..utils import (
    coerce_float_decimal,
    first_non_empty,
    normalize_1x2_market_name,
    normalize_selection,
    raw_hash_for_segment,
    split_home_away,
    utc_now,
)

logger = logging.getLogger("pipeline.extractor.synot")


def _add_synot_to_syspath() -> None:
    root = Path(__file__).resolve().parents[2]
    p = root / "synottip-sk-scraper"
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def fetch_raw(*, scraped_at_utc: str | None = None) -> dict[str, Any]:
    """
    Fetch raw odds from existing Synottip extractor (no HTTP server).

    Returns a dict with "odds": list[dict] where each dict is `OddsRecord.model_dump(mode="json")`.
    """
    _add_synot_to_syspath()
    from datetime import datetime, timedelta, timezone

    from synottip_api.models import OddsRecord, utc_now_iso  # type: ignore
    from synottip_api.synottip.upstream import FOOTBALL_CATEGORY_ID, SynottipUpstream  # type: ignore
    from synottip_api.synottip.utils import bytes_to_str, fixed32_to_float, ms_to_utc_iso  # type: ignore

    upstream = SynottipUpstream()

    # The upstream supports pagination via Top/Skip. The scraper's default method
    # uses skip=0 only; for arb density we want broader coverage here.
    scraped_at = scraped_at_utc or utc_now_iso()
    now = datetime.now(timezone.utc).astimezone()  # local tz for wcf_date_str()
    to = now + timedelta(days=7)

    t0 = time.monotonic()
    try:
        all_models: list[OddsRecord] = []
        seen_keys: set[str] = set()
        pages_fetched = 0
        top = 250
        page_debug: list[dict[str, object]] = []
        for skip in range(0, 2500, top):  # cap pages to keep runtime bounded
            raw_page = upstream.fetch_web_standard_events_raw(
                category_id=FOOTBALL_CATEGORY_ID,
                from_dt=now,
                to_dt=to,
                top=top,
                skip=skip,
            )
            decoded = upstream._decode_return_value(raw_page["ReturnValue"])

            # Synot-only diagnostics: validate upstream pagination payload shape.
            # We keep this lightweight and do not mutate the pipeline behavior here.
            try:
                lvl1_dbg = upstream._as_dict(decoded.get("1"))
                lvl2_dbg = upstream._as_dict(lvl1_dbg.get("1"))
                lvl3_dbg = upstream._as_dict(lvl2_dbg.get("4"))
                comps_dbg = lvl3_dbg.get("2", [])
                comps_n = len(comps_dbg) if isinstance(comps_dbg, list) else 0
                matches_n = 0
                if isinstance(comps_dbg, list):
                    for comp in comps_dbg:
                        comp_node = comp.get("1") if isinstance(comp, dict) else None
                        if not isinstance(comp_node, dict):
                            continue
                        matches = comp_node.get("5", [])
                        if isinstance(matches, list):
                            matches_n += len(matches)
                page_debug.append({"skip": int(skip), "comps": int(comps_n), "matches": int(matches_n)})
            except Exception as exc:  # noqa: BLE001
                page_debug.append({"skip": int(skip), "error": f"{type(exc).__name__}: {exc}"})

            # Reuse the scraper's parsing logic (copied from fetch_prematch_football_odds),
            # but apply it per page (critical for pagination correctness).
            lvl1 = upstream._as_dict(decoded.get("1"))
            lvl2 = upstream._as_dict(lvl1.get("1"))
            lvl3 = upstream._as_dict(lvl2.get("4"))
            comps = lvl3.get("2", [])

            page_models: list[OddsRecord] = []
            source_url = "https://sport.synottip.sk/WebServices/Api/SportsBettingService.svc/GetWebStandardEvents"

            for comp in comps if isinstance(comps, list) else []:
                comp_node = comp.get("1") if isinstance(comp, dict) else None
                if not isinstance(comp_node, dict):
                    continue
                league_name = bytes_to_str(comp_node.get("2"))
                matches = comp_node.get("5", [])
                if not isinstance(matches, list):
                    continue

                for match in matches:
                    if not isinstance(match, dict):
                        continue
                    event_id = bytes_to_str(match.get("5"))
                    event_name = bytes_to_str(match.get("2"))
                    start_ms = None
                    if isinstance(match.get("4"), dict):
                        start_ms = match["4"].get("1")
                    if not event_id or not event_name or not isinstance(start_ms, int):
                        continue
                    start_time_utc = ms_to_utc_iso(start_ms)

                    group = match.get("6")
                    if not isinstance(group, dict):
                        continue
                    market = group.get("3")
                    if not isinstance(market, dict):
                        continue
                    market_name = bytes_to_str(market.get("2")) or "Match"
                    selections = (market.get("6") or {}).get("4") if isinstance(market.get("6"), dict) else None
                    if not isinstance(selections, list):
                        continue

                    for sel in selections:
                        if not isinstance(sel, dict):
                            continue
                        sel_name = bytes_to_str(sel.get("2"))
                        odd = fixed32_to_float(sel.get("3"))
                        if not sel_name or odd is None:
                            continue
                        selection_name = {"0": "X"}.get(sel_name, sel_name)

                        m = OddsRecord.build(
                            event_id=event_id,
                            event_name=event_name,
                            start_time_utc=start_time_utc,
                            league_name=league_name,
                            market_name=market_name,
                            selection_name=selection_name,
                            odds_decimal=round(float(odd), 3),
                            scraped_at_utc=scraped_at,
                            source_url=source_url,
                            raw={
                                "synottip": {
                                    "event_internal_id": match.get("1"),
                                    "selection_id": bytes_to_str(sel.get("1")),
                                    "group_name": bytes_to_str(group.get("2")),
                                    "market_id": bytes_to_str(market.get("1")),
                                    "skip": skip,
                                }
                            },
                        )
                        if m.market_key in seen_keys:
                            continue
                        seen_keys.add(m.market_key)
                        page_models.append(m)

            pages_fetched += 1
            if not page_models:
                # no events on this page -> stop paging
                break
            all_models.extend(page_models)

        payload = [m.model_dump(mode="json") for m in all_models]
        raw = {
            "bookmaker": "synottip_sk",
            "sport": "football",
            "scraped_at_utc": scraped_at,
            "meta": {"pages_fetched": pages_fetched, "top": top},
            "odds": payload,
        }
    except Exception as exc:  # noqa: BLE001
        raise ExtractorError(book="synot", stage="fetch_raw", message=f"{type(exc).__name__}: {exc}") from exc
    finally:
        try:
            upstream.http.close()  # type: ignore[attr-defined]
        except Exception:
            pass

    dur_s = time.monotonic() - t0
    if not isinstance(raw, dict) or not isinstance(raw.get("odds"), list):
        raise ExtractorError(book="synot", stage="fetch_raw", message=f"unexpected raw shape: {type(raw).__name__}")
    odds = [r for r in raw["odds"] if isinstance(r, dict)]
    logger.info(
        "fetch_ok",
        extra={
            "book": "synot",
            "duration_seconds": round(dur_s, 3),
            "raw_odds": len(odds),
            "pages_fetched": int((raw.get("meta") or {}).get("pages_fetched") or 0),
            "page_top": int((raw.get("meta") or {}).get("top") or 0),
            # Diagnostics: what pages looked like before parsing.
            "page_debug": page_debug[:15],
        },
    )
    return raw


def _normalize_market(market_name: str) -> str:
    m = (market_name or "").strip()
    if not m:
        return "UNKNOWN"
    m2 = normalize_1x2_market_name(m)
    return m2 or m


def map_raw(raw: Any, *, fetched_at_utc=None) -> list[NormalizedOdds]:
    fetched_at = fetched_at_utc or utc_now()

    records: list[dict[str, Any]]
    if isinstance(raw, dict) and isinstance(raw.get("odds"), list):
        records = [r for r in raw["odds"] if isinstance(r, dict)]
    elif isinstance(raw, list):
        records = [r for r in raw if isinstance(r, dict)]
    else:
        raise ValueError(f"Unsupported Synottip raw shape: {type(raw).__name__}")

    # Synot-only diagnostics: counts + small raw sample to isolate "normalized=0".
    if records:
        logger.info(
            "synot_map_raw_input",
            extra={
                "book": "synot",
                "raw_items_count": len(records),
                "sample_raw_entries": [
                    {
                        "event_id": r.get("event_id"),
                        "event_name": r.get("event_name"),
                        "start_time_utc": r.get("start_time_utc"),
                        "market_key": r.get("market_key") or r.get("marketKey"),
                        "market_name": r.get("market_name"),
                        "selection_name": r.get("selection_name"),
                        "odds_decimal": r.get("odds_decimal"),
                        "raw_synot_meta": (r.get("raw") or {}).get("synottip") if isinstance(r.get("raw"), dict) else None,
                    }
                    for r in records[:5]
                ],
            },
        )
    else:
        logger.warning("synot_map_raw_input_empty", extra={"book": "synot", "raw_items_count": 0})

    out: list[NormalizedOdds] = []
    for r in records:
        sport = str(r.get("sport") or "football")
        league = first_non_empty([r.get("league_name"), r.get("leagueName")])
        source_event_id = str(r.get("event_id") or "")
        source_market_id = first_non_empty([r.get("market_key"), r.get("marketKey")])
        event_name = r.get("event_name")

        home, away = split_home_away(str(event_name) if event_name else "")
        home = home or "UNKNOWN_HOME"
        away = away or "UNKNOWN_AWAY"

        market = _normalize_market(str(r.get("market_name") or "UNKNOWN"))
        selection = normalize_selection(str(r.get("selection_name") or "UNKNOWN")) or "UNKNOWN"

        odds = r.get("odds_decimal")
        odds_f = coerce_float_decimal(odds)
        # Upstreams occasionally emit odds=1.0 placeholders; skip instead of failing the whole run.
        if odds_f <= 1.0:
            continue

        start_dt = first_non_empty([r.get("start_time_utc"), r.get("startTimeUtc")]) or fetched_at

        out.append(
            NormalizedOdds.build(
                book="synot",
                sport=sport,
                league=str(league) if league is not None else None,
                source_event_id=source_event_id,
                source_market_id=str(source_market_id) if source_market_id is not None else None,
                event_name_raw=str(event_name) if event_name is not None else None,
                home_raw=home,
                away_raw=away,
                start_time_utc=start_dt,
                market=market,
                selection=selection,
                odds_decimal=odds_f,
                fetched_at_utc=fetched_at,
                raw_hash=raw_hash_for_segment(r.get("raw") if isinstance(r.get("raw"), dict) else r),
            )
        )

    market_counts = Counter(o.market for o in out)
    logger.info(
        "synot_map_raw_output",
        extra={
            "book": "synot",
            "raw_items_count": len(records),
            "mapped_rows_before_canonical_filter": len(out),
            "market_counts": dict(market_counts),
        },
    )
    return out

