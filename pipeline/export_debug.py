from __future__ import annotations

import argparse
import csv
from pathlib import Path

from .storage import DEFAULT_DB_PATH, connect, init_db


def export_latest_csv(*, db_path: Path, out_path: Path, limit: int = 500) -> int:
    conn = connect(db_path)
    try:
        init_db(conn)
        rows = conn.execute(
            """
            SELECT
              book, fetched_at, source_event_id, source_market_id,
              sport, league, home_raw, away_raw, home_norm, away_norm, start_time_utc,
              market, selection, odds_decimal, raw_hash
            FROM odds_snapshot
            ORDER BY fetched_at DESC, id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [])
            if rows:
                w.writeheader()
                for r in rows:
                    w.writerow(dict(r))
        return len(rows)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export latest normalized odds rows to CSV.")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite DB path (default: data/odds.db)")
    parser.add_argument("--out", default=str(Path("data") / "odds_snapshot_latest.csv"), help="CSV output path")
    parser.add_argument("--limit", type=int, default=500, help="Number of rows to export (default: 500)")
    args = parser.parse_args(argv)

    n = export_latest_csv(db_path=Path(args.db), out_path=Path(args.out), limit=int(args.limit))
    print(f"exported_rows={n} out={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

