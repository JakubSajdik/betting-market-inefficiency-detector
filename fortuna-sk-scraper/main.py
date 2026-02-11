from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import threading
from datetime import datetime, timezone
from pathlib import Path

from fortuna_scraper import config
from fortuna_scraper.discovery import discover_endpoints, fetch_page_state, write_discovery_report
from fortuna_scraper.http_client import HttpClient
from fortuna_scraper.logging import setup_logging
from fortuna_scraper.offer_api import OfferApiClient
from fortuna_scraper.parsers import SchemaChangedError, filter_empty, parse_records_from_json
from fortuna_scraper.storage import Storage, export_jsonl
from fortuna_scraper.ws_scraper import build_scraped_at, capture_ws_payloads, select_recent_payloads

logger = logging.getLogger("fortuna.main")


def parse_bool(value: str) -> bool:
    return value.lower() in {"1", "true", "yes", "y"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fortuna prematch odds scraper")
    parser.add_argument(
        "--sports",
        default=",".join(config.SPORTS),
        help="Comma-separated sports list",
    )
    parser.add_argument("--interval", type=int, default=120)
    parser.add_argument("--headless", type=parse_bool, default=True)
    parser.add_argument("--db", default="data/fortuna_odds.sqlite")
    parser.add_argument("--export-jsonl", default="")
    parser.add_argument(
        "--mode",
        choices=["production", "discovery"],
        default="production",
    )
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument(
        "--discovery-output",
        default="data/samples",
        help="Directory for discovery reports",
    )
    return parser.parse_args()


def run_discovery(sports: list[str], headless: bool, output_dir: Path) -> None:
    logger.info("discovery_start", extra={"sports": sports})
    candidates = asyncio.run(discover_endpoints(sports, headless, output_dir))
    report_path = write_discovery_report(candidates, output_dir)
    logger.info("discovery_complete", extra={"report_path": str(report_path)})


def scrape_sport_http(
    client: HttpClient,
    offer_api: OfferApiClient,
    sport: str,
    scraped_at_utc: str,
) -> list:
    hints = config.ENDPOINT_HINTS.get(sport, [])
    records = []
    for hint in hints:
        try:
            payload = client.request_json(
                hint.method,
                hint.url,
                headers=hint.headers,
                payload=hint.payload,
            )
            records = parse_records_from_json(
                payload,
                sport=sport,
                source_url=hint.url,
                scraped_at_utc=scraped_at_utc,
            )
            records = filter_empty(records)
            if records:
                logger.info(
                    "http_records_parsed",
                    extra={"sport": sport, "count": len(records), "url": hint.url},
                )
                return records
        except SchemaChangedError as exc:
            logger.error(
                "schema_changed_http",
                extra={"sport": sport, "url": hint.url, "error": str(exc)},
            )
        except Exception as exc:
            logger.warning(
                "http_fetch_failed",
                extra={"sport": sport, "url": hint.url, "error": str(exc)},
            )
    if records:
        return records

    try:
        records = offer_api.fetch_prematch_records(sport, scraped_at_utc)
        if records:
            logger.info(
                "offer_api_records_parsed",
                extra={"sport": sport, "count": len(records)},
            )
        return records
    except Exception as exc:
        logger.warning(
            "offer_api_failed",
            extra={"sport": sport, "error": str(exc)},
        )
        return []


def scrape_sport_playwright(
    sport: str,
    scraped_at_utc: str,
    headless: bool,
) -> list:
    payload, url = asyncio.run(fetch_page_state(sport, headless=headless))
    if not payload:
        logger.error("playwright_no_payload", extra={"sport": sport, "url": url})
        return []
    try:
        records = parse_records_from_json(
            payload,
            sport=sport,
            source_url=url,
            scraped_at_utc=scraped_at_utc,
        )
        records = filter_empty(records)
        logger.info(
            "playwright_records_parsed",
            extra={"sport": sport, "count": len(records), "url": url},
        )
        return records
    except SchemaChangedError as exc:
        logger.error(
            "schema_changed_playwright",
            extra={"sport": sport, "url": url, "error": str(exc)},
        )
        return []


def scrape_sport_ws(
    sport: str,
    scraped_at_utc: str,
    headless: bool,
) -> list:
    payloads, url = asyncio.run(
        capture_ws_payloads(
            sport=sport,
            headless=headless,
            capture_seconds=config.WS_CAPTURE_SECONDS,
        )
    )
    payloads = select_recent_payloads(payloads)
    records = []
    for payload in payloads:
        try:
            parsed = parse_records_from_json(
                payload,
                sport=sport,
                source_url=url,
                scraped_at_utc=scraped_at_utc,
            )
            parsed = filter_empty(parsed)
            if parsed:
                records.extend(parsed)
        except SchemaChangedError:
            continue
    if records:
        logger.info(
            "ws_records_parsed",
            extra={"sport": sport, "count": len(records), "url": url},
        )
    return records


def run_production(
    sports: list[str],
    interval: int,
    headless: bool,
    db_path: str,
    export_jsonl_path: str,
) -> None:
    storage = Storage(db_path)
    client = HttpClient()
    offer_api = OfferApiClient(client)
    stop_event = threading.Event()

    def handle_signal(_sig, _frame):
        logger.info("shutdown_requested")
        stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_signal)

    while not stop_event.is_set():
        scraped_at_utc = build_scraped_at()
        total = 0
        for sport in sports:
            records = scrape_sport_http(client, offer_api, sport, scraped_at_utc)
            if not records:
                records = scrape_sport_ws(sport, scraped_at_utc, headless)
            if not records:
                records = scrape_sport_playwright(sport, scraped_at_utc, headless)
            if records:
                total += storage.upsert_records(records)
                if export_jsonl_path:
                    export_jsonl(records, export_jsonl_path)
        logger.info("cycle_complete", extra={"records": total})
        stop_event.wait(interval)

    client.close()
    logger.info("shutdown_complete")


def main() -> None:
    args = parse_args()
    setup_logging(args.log_level)
    sports = [s.strip() for s in args.sports.split(",") if s.strip()]

    if args.mode == "discovery":
        run_discovery(sports, args.headless, Path(args.discovery_output))
    else:
        run_production(
            sports=sports,
            interval=args.interval,
            headless=args.headless,
            db_path=args.db,
            export_jsonl_path=args.export_jsonl,
        )


if __name__ == "__main__":
    main()
