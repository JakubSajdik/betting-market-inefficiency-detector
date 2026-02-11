from __future__ import annotations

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
    normalize_team_name,
    raw_hash_for_segment,
    split_home_away,
    utc_now,
)

logger = logging.getLogger("pipeline.extractor.chance")


def _add_chance_to_syspath() -> None:
    root = Path(__file__).resolve().parents[2]
    p = root / "chance-sk-scaper"
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def fetch_raw(
    *,
    days_ahead: int = 3,
    max_matches: int = 30,
    page_size: int = 60,
) -> dict[str, Any]:
    """
    Fetch raw odds from existing Chance extractor (no HTTP server).

    Returns a dict with "odds": list[dict] where each dict is `OddsRecord.model_dump(mode="json")`.
    """
    _add_chance_to_syspath()
    from datetime import UTC, datetime

    from chance_sk_unofficial.chance_offer_api import ChanceOfferApi, SearchParams  # type: ignore

    api = ChanceOfferApi()
    scraped_at = datetime.now(tz=UTC)
    params = SearchParams(days_ahead=days_ahead, max_matches=max_matches, page_size=page_size)
    t0 = time.monotonic()
    try:
        models = api.fetch_prematch_football_odds(scraped_at_utc=scraped_at, params=params)
        payload = [m.model_dump(mode="json") for m in models]
        raw = {
            "bookmaker": "chance.sk",
            "sport": "football",
            "scraped_at_utc": scraped_at.isoformat(),
            "odds": payload,
        }
    except Exception as exc:  # noqa: BLE001
        raise ExtractorError(book="chance", stage="fetch_raw", message=f"{type(exc).__name__}: {exc}") from exc

    dur_s = time.monotonic() - t0
    if not isinstance(raw, dict) or not isinstance(raw.get("odds"), list):
        raise ExtractorError(book="chance", stage="fetch_raw", message=f"unexpected raw shape: {type(raw).__name__}")
    odds = [r for r in raw["odds"] if isinstance(r, dict)]
    logger.info(
        "fetch_ok",
        extra={
            "book": "chance",
            "duration_seconds": round(dur_s, 3),
            "raw_odds": len(odds),
            "days_ahead": int(days_ahead),
            "max_matches": int(max_matches),
            "page_size": int(page_size),
        },
    )
    return raw


def _extract_total(text: str) -> float | None:
    import re

    mm = re.search(r"(\d+(?:[.,]\d+)?)", text)
    if not mm:
        return None
    try:
        return float(mm.group(1).replace(",", "."))
    except ValueError:
        return None


def _is_pure_ou_market(market_name: str) -> bool:
    """
    Return True only for the "pure" OU market (to avoid ambiguity from combo markets).

    Chance has many markets that *contain* the substring "počet gólov v zápase" but are
    semantically different (result+goals, scorer+goals, goals+BTTS, etc.). Those MUST NOT
    be canonicalized to OU_2.5.
    """
    m = (market_name or "").strip()
    if not m:
        return False

    m_low = " ".join(m.lower().split())

    # Strict allowlist: only the pure OU market name.
    #
    # Chance also offers many combo markets that include the phrase "počet gólov v zápase"
    # but are not the standalone OU market (e.g. "Výsledok ... a počet gólov ..."). Those
    # must not be mapped to OU_2.5 because they collide and cause ambiguity drops.
    base = m_low.split("(", 1)[0].strip(" :;-–—\t")
    return base in {
        "počet gólov v zápase",
        "pocet golov v zapase",
        "over/under",
        "over under",
    }


def _canonicalize_subset(
    *,
    market_name: str,
    selection_name: str,
    home_raw: str,
    away_raw: str,
) -> tuple[str, str] | None:
    """
    Canonicalize only the subset we use for v1 arb:
    - 1X2 (HOME/DRAW/AWAY)
    - DC (HOME_OR_DRAW / HOME_OR_AWAY / DRAW_OR_AWAY)
    - OU_2.5 (OVER/UNDER)
    - BTTS (YES/NO)

    Everything else stays raw.
    """
    m = (market_name or "").strip()
    s = (selection_name or "").strip()
    if not m or not s:
        return None

    m_low = m.lower()
    s_low = s.lower()
    s_norm = normalize_selection(s)

    # 1X2: only when selection is clearly 1/X/2.
    # Chance uses Slovak "Výsledok zápasu" for full-time 1X2.
    is_full_time_result = m_low in {"zapas", "zápas", "1x2", "výsledok zápasu", "vysledok zapasu"}
    if is_full_time_result or (normalize_1x2_market_name(m) == "1X2"):
        if s_norm in {"HOME", "DRAW", "AWAY"}:
            return "1X2", s_norm
        # Chance often uses team names instead of "1"/"2" in the 1X2 table.
        home_n = normalize_team_name(home_raw)
        away_n = normalize_team_name(away_raw)
        sel_n = normalize_team_name(s)
        if home_n and sel_n == home_n:
            return "1X2", "HOME"
        if away_n and sel_n == away_n:
            return "1X2", "AWAY"

    # DC: explicit codes.
    if s.strip().upper() in {"1X", "X1", "X2", "2X", "12"}:
        return "DC", normalize_selection(s.strip().upper()) or s

    # DC: Slovak phrases.
    if "nebude rem" in s_low:  # "Nebude remíza"
        return "DC", "HOME_OR_AWAY"

    if s_low.startswith("neprehra "):
        # "Neprehra <team>" -> team-or-draw. Infer which side from team name.
        # Compare via simple normalization (accents stripped, stopwords removed).
        home_n = normalize_team_name(home_raw)
        away_n = normalize_team_name(away_raw)
        sel_n = normalize_team_name(s)
        if home_n and home_n in sel_n:
            return "DC", "HOME_OR_DRAW"
        if away_n and away_n in sel_n:
            return "DC", "DRAW_OR_AWAY"

    # OU_2.5
    if _is_pure_ou_market(m):
        total = _extract_total(s) or _extract_total(m)
        if total is not None and abs(total - 2.5) < 1e-9:
            if ("viac" in s_low) or ("over" in s_low):
                return "OU_2.5", "OVER"
            if ("menej" in s_low) or ("under" in s_low):
                return "OU_2.5", "UNDER"

    # BTTS
    if ("oba tímy" in m_low) or ("oba timy" in m_low) or ("both teams to score" in m_low) or ("btts" in m_low):
        if s_norm in {"YES", "NO"}:
            return "BTTS", s_norm

    return None


def map_raw(raw: Any, *, fetched_at_utc=None) -> list[NormalizedOdds]:
    fetched_at = fetched_at_utc or utc_now()

    records: list[dict[str, Any]]
    if isinstance(raw, dict) and isinstance(raw.get("odds"), list):
        records = [r for r in raw["odds"] if isinstance(r, dict)]
    elif isinstance(raw, list):
        records = [r for r in raw if isinstance(r, dict)]
    else:
        raise ValueError(f"Unsupported Chance raw shape: {type(raw).__name__}")

    out: list[NormalizedOdds] = []
    for r in records:
        sport = str(r.get("sport") or "football")
        league = first_non_empty([r.get("competition_name"), r.get("competitionName")])
        source_event_id = str(r.get("event_id") or "")
        source_market_id = first_non_empty([r.get("market_key"), r.get("marketKey")])
        event_name = r.get("event_name")

        home, away = split_home_away(str(event_name) if event_name else "")
        home = home or "UNKNOWN_HOME"
        away = away or "UNKNOWN_AWAY"

        market_name = str(r.get("market_name") or "UNKNOWN")
        selection_name = str(r.get("selection_name") or "UNKNOWN")

        canon = _canonicalize_subset(
            market_name=market_name,
            selection_name=selection_name,
            home_raw=home,
            away_raw=away,
        )
        if canon is not None:
            market, selection = canon
        else:
            # Leave as-is for now (raw market taxonomy).
            market = market_name.strip() or "UNKNOWN"
            selection = normalize_selection(selection_name) or selection_name or "UNKNOWN"

        odds = r.get("odds_decimal")
        odds_f = coerce_float_decimal(odds)
        # Upstreams occasionally emit odds=1.0 placeholders; skip instead of failing the whole run.
        if odds_f <= 1.0:
            continue

        start_dt = first_non_empty([r.get("starts_at_utc"), r.get("startsAtUtc")])
        if not start_dt:
            # Required field; last-resort fallback to "fetched_at" if upstream omitted starts_at_utc.
            start_dt = fetched_at

        out.append(
            NormalizedOdds.build(
                book="chance",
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

    return out

