import json
from pathlib import Path

from fortuna_scraper.parsers import (
    build_market_key,
    filter_empty,
    normalize_market,
    normalize_odds,
    normalize_selection,
    parse_records_from_json,
)


def load_sample(name: str) -> dict:
    path = Path(__file__).parents[1] / "data" / "samples" / name
    return json.loads(path.read_text(encoding="utf-8"))


def test_normalization_helpers():
    assert normalize_market("1x2") == "1X2"
    assert normalize_selection("home") == "Home"
    assert normalize_odds("1,75") == 1.75


def test_parse_fortuna_sample():
    payload = load_sample("sample_fortuna_v1.json")
    records = parse_records_from_json(
        payload,
        sport="football",
        source_url="https://example.com",
        scraped_at_utc="2026-02-09T12:00:00Z",
    )
    records = filter_empty(records)
    assert len(records) >= 4
    record = records[0]
    assert record.bookmaker == "fortuna.sk"
    assert record.event_name == "Team A vs Team B"
    assert record.start_time_utc.endswith("+00:00") or record.start_time_utc.endswith("Z")
    assert record.market
    assert record.selection
    assert record.market_key == build_market_key(
        record.event_id, record.market, record.selection
    )
