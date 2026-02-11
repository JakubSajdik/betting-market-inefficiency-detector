"""
Extractor entrypoints + raw output shapes (as of 2026-02-11)
===========================================================

Goal of this file: document how to call each existing "unofficial odds API"
scraper/extractor without changing its logic, and what "raw" data structure
it returns so we can normalize it consistently.

NOTE: The pipeline does NOT run local HTTP servers. It imports and calls the
underlying service/client classes directly to get the same payloads.

---

1) Fortuna (folder: ./fortuna-sk-scraper/)

Primary entrypoint(s):
- Local HTTP API: `fortuna_sk-scraper/fortuna_scraper/api.py`
  - Underlying class: `fortuna_scraper.api.FortunaService`
  - Method we call: `FortunaService.fetch_prematch_odds(sports=[...])`

How to call (in-process import):
    from fortuna_scraper.api import FortunaService
    svc = FortunaService(timeout_seconds=20.0)
    raw = svc.fetch_prematch_odds(["football"], cache_ttl_seconds=0.0)
    svc.close()

Raw output shape:
- dict with keys like:
  - "bookmaker": "fortuna.sk"
  - "scraped_at_utc": "<iso str>"
  - "records": list[dict]
- each record is a dict (from `dataclasses.asdict(OddsRecord)`) with:
  - sport, league, event_name, start_time_utc (ISO str), home_team, away_team,
    market, selection, odds_decimal, event_id, market_key, scraped_at_utc, ...

---

2) Chance (folder: ./chance-sk-scaper/)

Primary entrypoint(s):
- Underlying fetcher: `chance_sk_unofficial/chance_offer_api.py`
  - Class: `ChanceOfferApi`
  - Method we call: `ChanceOfferApi.fetch_prematch_football_odds(...)`

How to call (in-process import):
    from chance_sk_unofficial.chance_offer_api import ChanceOfferApi, SearchParams
    from datetime import datetime, UTC
    api = ChanceOfferApi()
    raw_models = api.fetch_prematch_football_odds(
        scraped_at_utc=datetime.now(tz=UTC),
        params=SearchParams(days_ahead=3, max_matches=30, page_size=60),
    )
    raw = [m.model_dump(mode="json") for m in raw_models]

Raw output shape (we persist):
- list[dict] where each dict has:
  - scraped_at_utc (ISO or datetime-serialized), event_id, event_name,
    competition_name, starts_at_utc, market_name, selection_name, odds_decimal,
    market_key, raw (optional upstream fragment)

---

3) Synottip (folder: ./synottip-sk-scraper/)

Primary entrypoint(s):
- Underlying fetcher: `synottip_api/synottip/upstream.py`
  - Class: `SynottipUpstream`
  - Method we call: `SynottipUpstream.fetch_prematch_football_odds(...)`

How to call (in-process import):
    from synottip_api.synottip.upstream import SynottipUpstream
    upstream = SynottipUpstream()
    raw_models = upstream.fetch_prematch_football_odds(scraped_at_utc=None)
    raw = [m.model_dump(mode="json") for m in raw_models]

Raw output shape (we persist):
- list[dict] where each dict has:
  - event_id, event_name, league_name, start_time_utc (ISO str),
    market_name, selection_name, odds_decimal, market_key,
    scraped_at_utc (ISO str), raw (optional ids)
"""

