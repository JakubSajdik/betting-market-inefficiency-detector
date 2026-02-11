from __future__ import annotations

import logging
from typing import Any

from fortuna_scraper import config
from fortuna_scraper.http_client import HttpClient
from fortuna_scraper.parsers import filter_empty, parse_records_from_json

logger = logging.getLogger("fortuna.offer_api")

STRUCTURE_BASE = "https://api.ifortuna.sk/offer/structure/api/v1_0"
MARKETS_BASE = "https://api.ifortuna.sk/offer/markets/api/v1_0"


SPORT_SEO = {
    "football": "futbal",
    "hockey": "hokej",
    "basketball": "basketbal",
    "tennis": "tenis",
}


class OfferApiClient:
    def __init__(self, client: HttpClient) -> None:
        self.client = client
        self._sport_ids: dict[str, str] | None = None

    def _request(self, url: str) -> Any:
        return self.client.request_json("GET", url, headers=config.DEFAULT_HEADERS)

    def fetch_sport_ids(self) -> dict[str, str]:
        if self._sport_ids is not None:
            return self._sport_ids
        url = f"{STRUCTURE_BASE}/sports?timeFilter={config.TIME_FILTER}"
        data = self._request(url)
        mapping = {}
        if isinstance(data, list):
            for sport in data:
                seo = sport.get("seoName")
                sport_id = sport.get("id")
                if seo and sport_id:
                    mapping[seo] = sport_id
        self._sport_ids = mapping
        return mapping

    def fetch_tournaments(self, sport_id: str) -> list[dict[str, Any]]:
        url = (
            f"{STRUCTURE_BASE}/sport/{sport_id}/tournaments?categories=true"
            f"&timeFilter={config.TIME_FILTER}"
        )
        data = self._request(url)
        tournaments = data.get("tournaments") if isinstance(data, dict) else []
        return tournaments or []

    def fetch_fixtures_for_tournament(self, tournament_id: str) -> list[dict[str, Any]]:
        url = (
            f"{STRUCTURE_BASE}/tournament/{tournament_id}/matches?"
            f"timeFilter={config.TIME_FILTER}"
        )
        data = self._request(url)
        fixtures = data.get("fixtures") if isinstance(data, dict) else []
        return fixtures or []

    def fetch_markets_for_fixture(self, fixture_id: str) -> list[dict[str, Any]]:
        suffix = "markets/overview" if config.USE_MARKETS_OVERVIEW else "markets"
        url = f"{MARKETS_BASE}/fixture/{fixture_id}/{suffix}"
        data = self._request(url)
        return data if isinstance(data, list) else []

    def fetch_prematch_records(
        self,
        sport: str,
        scraped_at_utc: str,
    ) -> list:
        seo = SPORT_SEO.get(sport, sport)
        sport_ids = self.fetch_sport_ids()
        sport_id = sport_ids.get(seo)
        if not sport_id:
            logger.warning("sport_id_missing", extra={"sport": sport, "seo": seo})
            return []

        tournaments = self.fetch_tournaments(sport_id)
        records = []
        for tournament in tournaments:
            if tournament.get("fixturesCount", 0) == 0:
                continue
            if sport == "football" and tournament.get("categorySeoName") == "efutbal":
                continue
            tournament_id = tournament.get("id")
            if not tournament_id:
                continue
            fixtures = self.fetch_fixtures_for_tournament(tournament_id)
            for fixture in fixtures:
                if fixture.get("kind") == "LIVE":
                    continue
                fixture_id = fixture.get("id")
                if not fixture_id:
                    continue
                markets = self.fetch_markets_for_fixture(fixture_id)
                if not markets:
                    continue
                payload = {"fixtures": [fixture], "markets": markets}
                parsed = parse_records_from_json(
                    payload,
                    sport=sport,
                    source_url=f"{MARKETS_BASE}/fixture/{fixture_id}/markets",
                    scraped_at_utc=scraped_at_utc,
                )
                parsed = filter_empty(parsed)
                if parsed:
                    records.extend(parsed)
        return records
