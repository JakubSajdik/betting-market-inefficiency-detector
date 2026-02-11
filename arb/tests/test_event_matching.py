from __future__ import annotations

from arb.event_matching import build_event_map
from arb.util import SnapshotMode, isoformat_z, parse_datetime_utc, round_dt_to_nearest_5min, sha1_hex


def test_strict_matching_deterministic_global_event_id(tmp_db):
    # Two books, same teams, kickoff within 10 minutes => same cluster => deterministic gid.
    fetched_at = "2026-02-11T12:00:00Z"
    tmp_db.executemany(
        """
        INSERT INTO odds_snapshot(
          book, fetched_at, source_event_id, sport, league,
          home_norm, away_norm, start_time_utc, market, selection, odds_decimal, raw_hash
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("fortuna", fetched_at, "E1", "football", "L", "team-a", "team-b", "2026-02-11T18:00:00Z", "1X2", "HOME", 2.0, "h1"),
            ("chance", fetched_at, "E9", "football", "L", "team-a", "team-b", "2026-02-11T18:06:00Z", "1X2", "HOME", 2.0, "h2"),
        ],
    )

    stats = build_event_map(tmp_db, mode=SnapshotMode.latest_per_book())
    assert stats.matched_clusters == 1

    # Canonical kickoff uses the "median" (right-middle for even counts via n//2),
    # i.e. for n=2: index 1 => the later event.
    # Then rounded to 5 minutes.
    median = parse_datetime_utc("2026-02-11T18:06:00Z")
    rounded = round_dt_to_nearest_5min(median)
    kickoff_iso = isoformat_z(rounded)
    expected_gid = sha1_hex(f"football|team-a|team-b|{kickoff_iso}")

    rows = tmp_db.execute("SELECT book, source_event_id, global_event_id FROM event_map ORDER BY book").fetchall()
    assert len(rows) == 2
    assert all(r["global_event_id"] == expected_gid for r in rows)


def test_kickoff_rounding_is_floor_to_5_min():
    dt = parse_datetime_utc("2026-02-11T18:09:59Z")
    floored = round_dt_to_nearest_5min(dt)
    assert isoformat_z(floored) == "2026-02-11T18:05:00Z"

