from __future__ import annotations

import json
from datetime import timezone
from pathlib import Path

from pipeline.mappers import chance, fortuna, synot
from pipeline.utils import utc_now


def _load_sample(name: str):
    p = Path(__file__).resolve().parents[1] / "samples" / f"{name}.json"
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def _assert_normalized(rows, book: str):
    assert isinstance(rows, list)
    assert rows, "expected non-empty normalized odds"
    for r in rows:
        assert r.book == book
        assert r.odds_decimal == float(r.odds_decimal)
        assert r.fetched_at_utc.tzinfo == timezone.utc
        assert r.start_time_utc.tzinfo == timezone.utc
        assert r.raw_hash
        assert r.home_norm
        assert r.away_norm


def test_map_fortuna_sample():
    raw = _load_sample("fortuna")
    rows = fortuna.map_raw(raw, fetched_at_utc=utc_now())
    _assert_normalized(rows, "fortuna")


def test_map_chance_sample():
    raw = _load_sample("chance")
    rows = chance.map_raw(raw, fetched_at_utc=utc_now())
    _assert_normalized(rows, "chance")


def test_map_synot_sample():
    raw = _load_sample("synot")
    rows = synot.map_raw(raw, fetched_at_utc=utc_now())
    _assert_normalized(rows, "synot")

