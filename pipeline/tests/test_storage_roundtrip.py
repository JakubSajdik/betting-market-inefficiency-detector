from __future__ import annotations

import json
from pathlib import Path

from pipeline.mappers import chance, fortuna, synot
from pipeline.storage import connect, init_db, insert_fetch_run_start, insert_odds_snapshot, insert_raw_blob, transaction, update_fetch_run_finish
from pipeline.utils import stable_json_dumps, utc_now


def _load_sample(name: str):
    p = Path(__file__).resolve().parents[1] / "samples" / f"{name}.json"
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def test_sqlite_roundtrip_tmpdb(tmp_path):
    db_path = tmp_path / "odds.db"
    conn = connect(db_path)
    try:
        init_db(conn)
        started = utc_now()
        fetched = started

        with transaction(conn):
            run_id = insert_fetch_run_start(conn, book="fortuna", started_at=started)

        raw = _load_sample("fortuna")
        with transaction(conn):
            insert_raw_blob(conn, book="fortuna", fetched_at=fetched, raw_json_text=stable_json_dumps(raw), max_chars=50_000)

        rows = fortuna.map_raw(raw, fetched_at_utc=fetched)
        assert rows

        with transaction(conn):
            n = insert_odds_snapshot(conn, rows)
            update_fetch_run_finish(
                conn,
                run_id=run_id,
                finished_at=utc_now(),
                duration_seconds=0.1,
                status="ok",
                error=None,
                raw_count=len(raw.get("records") or []),
                normalized_count=n,
            )

        c1 = conn.execute("select count(*) from odds_snapshot where book = 'fortuna'").fetchone()[0]
        assert int(c1) == int(n)

        # Basic sanity: other mappers can run without touching the DB.
        assert chance.map_raw(_load_sample("chance"), fetched_at_utc=fetched)
        assert synot.map_raw(_load_sample("synot"), fetched_at_utc=fetched)
    finally:
        conn.close()

