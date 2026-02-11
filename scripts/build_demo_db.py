from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


TABLES = ["fetch_runs", "raw_blobs", "odds_snapshot", "event_map", "opportunities"]


def create_schema(src: sqlite3.Connection, dst: sqlite3.Connection) -> None:
    rows = src.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    for name, sql in rows:
        if name in TABLES and sql:
            dst.execute(sql)
    dst.commit()


def copy_rows(src: sqlite3.Connection, dst: sqlite3.Connection, *, max_snapshots: int, max_raw_blobs: int) -> None:
    # 1) Copy the newest odds_snapshot rows.
    snap_rows = src.execute(
        "SELECT * FROM odds_snapshot ORDER BY fetched_at DESC, id DESC LIMIT ?", (int(max_snapshots),)
    ).fetchall()

    # Use the copied snapshot rows as the source of truth for which books/events to include in the demo DB.
    books_in_demo = sorted({str(r["book"]) for r in snap_rows}) if snap_rows else []
    pairs_in_demo = sorted({(str(r["book"]), str(r["source_event_id"])) for r in snap_rows}) if snap_rows else []

    if snap_rows:
        cols = [r[1] for r in src.execute("PRAGMA table_info(odds_snapshot)").fetchall()]
        placeholders = ", ".join(["?"] * len(cols))
        dst.executemany(
            f"INSERT INTO odds_snapshot ({', '.join(cols)}) VALUES ({placeholders})",
            [tuple(r[c] for c in cols) for r in snap_rows],
        )

    # 2) Copy event_map rows for the involved (book, source_event_id) pairs.
    if pairs_in_demo:
        em_cols = [r[1] for r in src.execute("PRAGMA table_info(event_map)").fetchall()]
        placeholders = ", ".join(["?"] * len(em_cols))
        # Use a temp table inside *src* so we avoid huge OR lists and stay deterministic.
        src.execute("DROP TABLE IF EXISTS _demo_pairs;")
        src.execute("CREATE TEMP TABLE _demo_pairs(book TEXT NOT NULL, source_event_id TEXT NOT NULL);")
        src.executemany("INSERT INTO _demo_pairs(book, source_event_id) VALUES (?, ?);", pairs_in_demo)
        em_rows = src.execute(
            """
            SELECT em.*
            FROM event_map em
            JOIN _demo_pairs p ON p.book = em.book AND p.source_event_id = em.source_event_id
            """
        ).fetchall()
        dst.executemany(
            f"INSERT INTO event_map ({', '.join(em_cols)}) VALUES ({placeholders})",
            [tuple(r[c] for c in em_cols) for r in em_rows],
        )

    # 3) Copy recent fetch_runs per book.
    fr_cols = [r[1] for r in src.execute("PRAGMA table_info(fetch_runs)").fetchall()]
    if books_in_demo:
        placeholders_in = ", ".join(["?"] * len(books_in_demo))
        fr_rows = src.execute(
            f"""
            SELECT *
            FROM fetch_runs
            WHERE id IN (
              SELECT MAX(id) FROM fetch_runs WHERE book IN ({placeholders_in}) GROUP BY book
            )
            ORDER BY book
            """,
            books_in_demo,
        ).fetchall()
    else:
        fr_rows = []
    if fr_rows:
        placeholders = ", ".join(["?"] * len(fr_cols))
        dst.executemany(
            f"INSERT INTO fetch_runs ({', '.join(fr_cols)}) VALUES ({placeholders})",
            [tuple(r[c] for c in fr_cols) for r in fr_rows],
        )

    # 4) Copy a small number of raw blobs (optional).
    rb_cols = [r[1] for r in src.execute("PRAGMA table_info(raw_blobs)").fetchall()]
    rb_rows = src.execute(
        "SELECT * FROM raw_blobs ORDER BY fetched_at DESC, id DESC LIMIT ?", (int(max_raw_blobs),)
    ).fetchall()
    if rb_rows:
        placeholders = ", ".join(["?"] * len(rb_cols))
        dst.executemany(
            f"INSERT INTO raw_blobs ({', '.join(rb_cols)}) VALUES ({placeholders})",
            [tuple(r[c] for c in rb_cols) for r in rb_rows],
        )

    # 5) Copy a few opportunities rows (if any).
    opp_cols = [r[1] for r in src.execute("PRAGMA table_info(opportunities)").fetchall()]
    opp_rows = src.execute(
        "SELECT * FROM opportunities ORDER BY detected_at_utc DESC, id DESC LIMIT 200"
    ).fetchall()
    if opp_rows:
        placeholders = ", ".join(["?"] * len(opp_cols))
        dst.executemany(
            f"INSERT INTO opportunities ({', '.join(opp_cols)}) VALUES ({placeholders})",
            [tuple(r[c] for c in opp_cols) for r in opp_rows],
        )

    dst.commit()


def main() -> int:
    p = argparse.ArgumentParser(description="Build a small demo SQLite DB from a full odds.db")
    p.add_argument("--in", dest="inp", required=True, help="Input SQLite DB (e.g. data/odds.db)")
    p.add_argument("--out", dest="out", required=True, help="Output SQLite DB (e.g. data/demo_odds.db)")
    p.add_argument("--max-snapshots", type=int, default=15000, help="Max odds_snapshot rows to copy")
    p.add_argument("--max-raw-blobs", type=int, default=25, help="Max raw_blobs rows to copy")
    args = p.parse_args()

    in_path = Path(args.inp)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if not in_path.exists():
        raise SystemExit(f"Input DB not found: {in_path}")

    if out_path.exists():
        out_path.unlink()

    src = sqlite3.connect(str(in_path))
    src.row_factory = sqlite3.Row
    dst = sqlite3.connect(str(out_path))
    dst.row_factory = sqlite3.Row
    try:
        create_schema(src, dst)
        copy_rows(src, dst, max_snapshots=args.max_snapshots, max_raw_blobs=args.max_raw_blobs)
        dst.execute("VACUUM;")
        dst.commit()
    finally:
        src.close()
        dst.close()

    print(f"Wrote demo DB: {out_path} ({out_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

