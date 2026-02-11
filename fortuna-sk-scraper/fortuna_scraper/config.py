from __future__ import annotations

from dataclasses import dataclass

BASE_URL = "https://gm.ifortuna.sk"

SPORTS = ["football", "hockey", "basketball", "tennis"]

SPORT_URLS = {
    "football": f"{BASE_URL}/stavkovanie/futbal?filter=all&tab=matches",
    "hockey": f"{BASE_URL}/stavkovanie/hokej?filter=all&tab=matches",
    "basketball": f"{BASE_URL}/stavkovanie/basketbal?filter=all&tab=matches",
    "tennis": f"{BASE_URL}/stavkovanie/tenis?filter=all&tab=matches",
}


@dataclass(frozen=True)
class EndpointHint:
    name: str
    url: str
    method: str = "GET"
    headers: dict | None = None
    payload: dict | None = None


# Populated by discovery reports; add stable endpoints here.
ENDPOINT_HINTS: dict[str, list[EndpointHint]] = {
    "football": [],
    "hockey": [],
    "basketball": [],
    "tennis": [],
}

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "sk-SK,sk;q=0.9,en-US;q=0.8,en;q=0.7",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

WS_CAPTURE_SECONDS = 15
TIME_FILTER = "prematch"
USE_MARKETS_OVERVIEW = True

MARKET_ALIASES = {
    "1x2": "1X2",
    "1 x 2": "1X2",
    "moneyline": "Moneyline",
    "match winner": "Moneyline",
    "over/under": "Over/Under",
    "total": "Over/Under",
}

SELECTION_ALIASES = {
    "home": "Home",
    "away": "Away",
    "draw": "Draw",
}
