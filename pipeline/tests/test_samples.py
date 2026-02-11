from __future__ import annotations

import json
from pathlib import Path


def _load_sample(name: str):
    p = Path(__file__).resolve().parents[1] / "samples" / f"{name}.json"
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def test_sample_shape_fortuna():
    raw = _load_sample("fortuna")
    assert isinstance(raw, dict)
    # Fortuna supports two raw schemas in this repo:
    # - newer: {"records": [...]} (from FortunaService.fetch_prematch_odds)
    # - older: {"events": [...]} (legacy sample format)
    if isinstance(raw.get("records"), list):
        assert raw["records"], "expected non-empty records list"
        r0 = raw["records"][0]
        assert isinstance(r0, dict)
        assert "odds_decimal" in r0
    else:
        assert isinstance(raw.get("events"), list)
        assert raw["events"], "expected non-empty events list"
        ev0 = raw["events"][0]
        assert isinstance(ev0, dict)
        assert "id" in ev0
        assert "markets" in ev0


def test_sample_shape_chance():
    raw = _load_sample("chance")
    assert isinstance(raw, dict)
    assert isinstance(raw.get("odds"), list)
    assert raw["odds"], "expected non-empty odds list"
    r0 = raw["odds"][0]
    assert isinstance(r0, dict)
    assert "event_id" in r0
    assert "market_name" in r0
    assert "selection_name" in r0
    assert "odds_decimal" in r0


def test_sample_shape_synot():
    raw = _load_sample("synot")
    assert isinstance(raw, dict)
    assert isinstance(raw.get("odds"), list)
    assert raw["odds"], "expected non-empty odds list"
    r0 = raw["odds"][0]
    assert isinstance(r0, dict)
    assert "event_id" in r0
    assert "market_name" in r0
    assert "selection_name" in r0
    assert "odds_decimal" in r0

