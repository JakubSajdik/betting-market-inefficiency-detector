from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any, Iterable

from fortuna_scraper import config
from fortuna_scraper.models import OddsRecord

logger = logging.getLogger("fortuna.parsers")

try:
    from dateutil import parser as date_parser  # type: ignore
except Exception:  # pragma: no cover - fallback
    date_parser = None


class SchemaChangedError(RuntimeError):
    pass


def normalize_text(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.strip().split())


def normalize_market(label: str | None) -> str:
    if not label:
        return ""
    lowered = normalize_text(label).lower()
    return config.MARKET_ALIASES.get(lowered, label.strip())


def normalize_selection(label: str | None) -> str:
    if not label:
        return ""
    lowered = normalize_text(label).lower()
    return config.SELECTION_ALIASES.get(lowered, label.strip())


def normalize_odds(value: Any) -> float:
    if value is None:
        raise ValueError("Missing odds value")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.replace(",", ".").strip()
        return float(cleaned)
    if isinstance(value, dict) and "decimal" in value:
        return float(value["decimal"])
    raise ValueError(f"Unsupported odds value: {value!r}")


def normalize_datetime(value: Any) -> str:
    if not value:
        return ""
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1_000_000_000_000:
            ts = ts / 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    if isinstance(value, str):
        if date_parser:
            dt = date_parser.parse(value)
        else:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    return ""


def build_event_id(
    sport: str,
    league: str | None,
    event_name: str,
    start_time: str,
    explicit_id: str | None = None,
) -> str:
    if explicit_id:
        return str(explicit_id)
    base = "|".join([sport, league or "", event_name, start_time])
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def build_market_key(event_id: str, market: str, selection: str) -> str:
    base = "|".join([event_id, market, selection])
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def parse_records_from_json(
    payload: Any,
    sport: str,
    source_url: str,
    scraped_at_utc: str,
) -> list[OddsRecord]:
    parsers = [parse_fortuna_offer, parse_fortuna_v1, parse_kambi_like]
    for parser in parsers:
        records = parser(payload, sport, source_url, scraped_at_utc)
        if records is not None:
            return records
    raise SchemaChangedError("No parser matched JSON payload")


def parse_fortuna_v1(
    payload: Any,
    sport: str,
    source_url: str,
    scraped_at_utc: str,
) -> list[OddsRecord] | None:
    if not isinstance(payload, dict):
        return None
    events = payload.get("events")
    if not isinstance(events, list):
        return None

    records: list[OddsRecord] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("live") or event.get("isLive"):
            continue
        league = event.get("league") or event.get("competition")
        name = event.get("name") or event.get("eventName")
        start_time = normalize_datetime(
            event.get("startTime") or event.get("start_time") or event.get("start")
        )
        participants = event.get("participants") or {}
        home = participants.get("home") or event.get("home")
        away = participants.get("away") or event.get("away")
        event_name = name or " vs ".join(
            [part for part in [home, away] if part]
        )
        event_id = build_event_id(
            sport=sport,
            league=league,
            event_name=event_name,
            start_time=start_time,
            explicit_id=event.get("id") or event.get("eventId"),
        )

        markets = event.get("markets") or []
        for market in markets:
            if not isinstance(market, dict):
                continue
            market_label = normalize_market(
                market.get("key") or market.get("name") or market.get("label")
            )
            selections = market.get("selections") or market.get("outcomes") or []
            for selection in selections:
                if not isinstance(selection, dict):
                    continue
                selection_label = normalize_selection(
                    selection.get("name") or selection.get("label")
                )
                try:
                    odds_decimal = normalize_odds(
                        selection.get("odds") or selection.get("price")
                    )
                except ValueError:
                    continue
                market_key = build_market_key(event_id, market_label, selection_label)
                records.append(
                    OddsRecord(
                        bookmaker="fortuna.sk",
                        sport=sport,
                        league=league,
                        event_name=event_name,
                        start_time_utc=start_time,
                        home_team=home,
                        away_team=away,
                        market=market_label,
                        selection=selection_label,
                        odds_decimal=odds_decimal,
                        source_url=source_url,
                        event_id=event_id,
                        market_key=market_key,
                        scraped_at_utc=scraped_at_utc,
                    )
                )
    return records


def _extract_participants(participants: Any) -> tuple[str | None, str | None]:
    if isinstance(participants, dict):
        home = participants.get("home")
        away = participants.get("away")
        return home, away
    if isinstance(participants, list):
        home = None
        away = None
        for participant in participants:
            if not isinstance(participant, dict):
                continue
            role = (participant.get("type") or participant.get("role") or "").lower()
            name = participant.get("name") or participant.get("teamName")
            if role in {"home", "host"}:
                home = name
            elif role in {"away", "guest"}:
                away = name
        return home, away
    return None, None


def parse_fortuna_offer(
    payload: Any,
    sport: str,
    source_url: str,
    scraped_at_utc: str,
) -> list[OddsRecord] | None:
    if isinstance(payload, dict) and "data" in payload and isinstance(payload["data"], dict):
        payload = payload["data"]

    if not isinstance(payload, dict):
        return None
    fixtures = payload.get("fixtures")
    markets = payload.get("markets")
    if not isinstance(fixtures, list) or not isinstance(markets, list):
        return None

    fixtures_by_id: dict[str, dict] = {}
    for fixture in fixtures:
        if not isinstance(fixture, dict):
            continue
        fixture_id = str(fixture.get("id") or fixture.get("fixtureId") or "")
        if fixture_id:
            fixtures_by_id[fixture_id] = fixture

    records: list[OddsRecord] = []
    for market in markets:
        if not isinstance(market, dict):
            continue
        fixture_id = str(market.get("fixtureId") or market.get("eventId") or "")
        fixture = fixtures_by_id.get(fixture_id)
        if not fixture:
            continue
        if (
            fixture.get("live")
            or fixture.get("isLive")
            or fixture.get("inPlay")
            or fixture.get("kind") == "LIVE"
        ):
            continue

        league = (
            fixture.get("tournamentName")
            or fixture.get("competitionName")
            or fixture.get("leagueName")
        )
        start_time = normalize_datetime(
            fixture.get("startTime")
            or fixture.get("start")
            or fixture.get("startTimeUtc")
            or fixture.get("startDatetime")
        )
        home, away = _extract_participants(fixture.get("participants"))
        if not home:
            home = fixture.get("homeName") or fixture.get("home")
        if not away:
            away = fixture.get("awayName") or fixture.get("away")
        event_name = fixture.get("name") or " vs ".join(
            [part for part in [home, away] if part]
        )
        event_id = build_event_id(
            sport=sport,
            league=league,
            event_name=event_name,
            start_time=start_time,
            explicit_id=fixture.get("id") or fixture.get("fixtureId"),
        )

        market_label = normalize_market(
            market.get("name")
            or market.get("marketTypeName")
            or market.get("marketName")
            or market.get("label")
        )
        selections = (
            market.get("outcomes")
            or market.get("selections")
            or market.get("prices")
            or []
        )
        for selection in selections:
            if not isinstance(selection, dict):
                continue
            selection_label = normalize_selection(
                selection.get("name")
                or selection.get("longName")
                or selection.get("label")
                or selection.get("type")
            )
            try:
                odds_decimal = normalize_odds(
                    selection.get("odds")
                    or selection.get("price")
                    or selection.get("oddsDecimal")
                )
            except ValueError:
                continue
            market_key = build_market_key(event_id, market_label, selection_label)
            records.append(
                OddsRecord(
                    bookmaker="fortuna.sk",
                    sport=sport,
                    league=league,
                    event_name=event_name,
                    start_time_utc=start_time,
                    home_team=home,
                    away_team=away,
                    market=market_label,
                    selection=selection_label,
                    odds_decimal=odds_decimal,
                    source_url=source_url,
                    event_id=event_id,
                    market_key=market_key,
                    scraped_at_utc=scraped_at_utc,
                )
            )
    return records


def parse_kambi_like(
    payload: Any,
    sport: str,
    source_url: str,
    scraped_at_utc: str,
) -> list[OddsRecord] | None:
    if not isinstance(payload, dict):
        return None
    events = payload.get("events")
    bet_offers = payload.get("betOffers") or payload.get("betoffers")
    if not isinstance(events, list) or not isinstance(bet_offers, list):
        return None

    events_by_id = {str(event.get("id")): event for event in events if isinstance(event, dict)}
    records: list[OddsRecord] = []
    for offer in bet_offers:
        if not isinstance(offer, dict):
            continue
        if offer.get("live") or offer.get("liveBetOffer"):
            continue
        event = events_by_id.get(str(offer.get("eventId")))
        if not event:
            continue
        league = event.get("group") or event.get("competition")
        home = event.get("homeName") or event.get("home")
        away = event.get("awayName") or event.get("away")
        event_name = event.get("name") or " vs ".join(
            [part for part in [home, away] if part]
        )
        start_time = normalize_datetime(
            event.get("start") or event.get("startTime")
        )
        event_id = build_event_id(
            sport=sport,
            league=league,
            event_name=event_name,
            start_time=start_time,
            explicit_id=event.get("id"),
        )
        market_label = normalize_market(offer.get("criterionLabel") or offer.get("label"))
        outcomes = offer.get("outcomes") or []
        for outcome in outcomes:
            if not isinstance(outcome, dict):
                continue
            selection_label = normalize_selection(outcome.get("label") or outcome.get("name"))
            try:
                odds_decimal = normalize_odds(outcome.get("odds") or outcome.get("oddsDecimal"))
            except ValueError:
                continue
            market_key = build_market_key(event_id, market_label, selection_label)
            records.append(
                OddsRecord(
                    bookmaker="fortuna.sk",
                    sport=sport,
                    league=league,
                    event_name=event_name,
                    start_time_utc=start_time,
                    home_team=home,
                    away_team=away,
                    market=market_label,
                    selection=selection_label,
                    odds_decimal=odds_decimal,
                    source_url=source_url,
                    event_id=event_id,
                    market_key=market_key,
                    scraped_at_utc=scraped_at_utc,
                )
            )
    return records


def filter_empty(records: Iterable[OddsRecord]) -> list[OddsRecord]:
    return [
        record
        for record in records
        if record.market and record.selection and record.event_name
    ]
