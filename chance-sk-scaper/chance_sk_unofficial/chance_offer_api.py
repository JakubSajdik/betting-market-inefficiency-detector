from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from .http_client import ChanceHttpClient, UpstreamError
from .models import EventRecord, OddsRecord


FOOTBALL_SUPERSPORT_ID = 16


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    # Upstream uses ISO-ish: "2026-02-11T20:30:00.000+01:00"
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _mk_market_key(event_id: str, market_name: str, selection_name: str) -> str:
    raw = f"{event_id}|{market_name}|{selection_name}".encode("utf-8", errors="replace")
    return hashlib.sha1(raw).hexdigest()


@dataclass(frozen=True)
class SearchParams:
    days_ahead: int = 3
    page_size: int = 80
    max_pages: int = 25
    max_matches: int = 60


class ChanceOfferApi:
    def __init__(self, http: ChanceHttpClient | None = None) -> None:
        self.http = http or ChanceHttpClient()

    def _search_match_ids_prematch_football(self, params: SearchParams) -> list[int]:
        now = datetime.now(tz=UTC)
        date_from_ms = int(now.timestamp() * 1000)
        date_to_ms = int((now + timedelta(days=int(params.days_ahead))).timestamp() * 1000)

        match_ids: list[int] = []

        for page in range(params.max_pages):
            j = self.http.request_json(
                "GET",
                "/rest/offer/v5/search/match",
                params={
                    "searchText": "",
                    "matchesEnded": "false",
                    "superSportId": str(FOOTBALL_SUPERSPORT_ID),
                    "dateFrom": str(date_from_ms),
                    "dateTo": str(date_to_ms),
                    "page": str(page),
                    "limit": str(params.page_size),
                },
            )

            results = (
                (j.get("matchesResults") or {}).get("results")
                if isinstance(j, dict)
                else None
            )
            if not results:
                break

            for r in results:
                mot = ((r.get("matchOfferType") or {}).get("matchOfferType") or "").upper()
                # Upstream uses "ODD" for prematch offer pages, and "LIVE" for in-play.
                if mot not in ("ODD", "PREMATCH"):
                    continue
                mid = r.get("matchId")
                if isinstance(mid, int):
                    match_ids.append(mid)
                if len(match_ids) >= params.max_matches:
                    return match_ids[: params.max_matches]

        # De-dupe while keeping order.
        seen: set[int] = set()
        out: list[int] = []
        for mid in match_ids:
            if mid in seen:
                continue
            seen.add(mid)
            out.append(mid)
        return out[: params.max_matches]

    def _fetch_match_detail(self, match_id: int) -> dict[str, Any]:
        j = self.http.request_json(
            "GET",
            f"/rest/offer/v3/matches/{match_id}",
            params={"fromResults": "false"},
        )
        if not isinstance(j, dict) or "match" not in j:
            raise UpstreamError("unexpected match detail shape", url=str(match_id))
        return j

    def fetch_prematch_football_events(self, *, scraped_at_utc: datetime, params: SearchParams) -> list[EventRecord]:
        match_ids = self._search_match_ids_prematch_football(params)
        events: list[EventRecord] = []
        for mid in match_ids:
            j = self._fetch_match_detail(mid)
            m = j.get("match") or {}

            starts_at = _parse_dt(m.get("dateClosed"))
            events.append(
                EventRecord(
                    scraped_at_utc=scraped_at_utc,
                    event_id=str(m.get("id") or mid),
                    event_name=m.get("nameFull"),
                    competition_id=str(m.get("competitionId")) if m.get("competitionId") is not None else None,
                    competition_name=m.get("competition"),
                    starts_at_utc=_to_utc(starts_at) if starts_at else None,
                    source_url=("https://www.chance.sk" + m.get("url")) if m.get("url") else None,
                )
            )
        return events

    def fetch_prematch_football_odds(self, *, scraped_at_utc: datetime, params: SearchParams) -> list[OddsRecord]:
        match_ids = self._search_match_ids_prematch_football(params)

        out: list[OddsRecord] = []
        for mid in match_ids:
            j = self._fetch_match_detail(mid)
            m = j.get("match") or {}

            event_id = str(m.get("id") or mid)
            event_name = m.get("nameFull")
            comp_id = str(m.get("competitionId")) if m.get("competitionId") is not None else None
            comp_name = m.get("competition")
            starts_at = _parse_dt(m.get("dateClosed"))
            starts_at_utc = _to_utc(starts_at) if starts_at else None
            source_url = ("https://www.chance.sk" + m.get("url")) if m.get("url") else None

            for table in m.get("eventTables") or []:
                market_name = table.get("name") or "UNKNOWN_MARKET"
                for box in table.get("boxes") or []:
                    selection_prefix = box.get("namePosition") or box.get("nameVisible") or ""
                    for cell in box.get("cells") or []:
                        odd = cell.get("odd")
                        if odd is None:
                            continue
                        try:
                            odds_decimal = float(odd)
                        except (TypeError, ValueError):
                            continue
                        selection_name = cell.get("name") or selection_prefix or "UNKNOWN"

                        out.append(
                            OddsRecord(
                                scraped_at_utc=scraped_at_utc,
                                event_id=event_id,
                                event_name=event_name,
                                competition_id=comp_id,
                                competition_name=comp_name,
                                starts_at_utc=starts_at_utc,
                                market_name=market_name,
                                selection_name=str(selection_name),
                                odds_decimal=odds_decimal,
                                market_key=_mk_market_key(event_id, market_name, str(selection_name)),
                                source_url=source_url,
                                raw={"matchId": mid, "eventTableId": table.get("id"), "boxId": box.get("id"), "cell": cell},
                            )
                        )

        return out
