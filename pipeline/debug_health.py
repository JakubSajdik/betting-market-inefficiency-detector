from __future__ import annotations

import argparse
from pathlib import Path

from .storage import DEFAULT_DB_PATH, connect, init_db


def print_latest_market_counts(*, db_path: Path, top: int = 20, book: str | None = None) -> None:
    conn = connect(db_path)
    try:
        init_db(conn)

        books: list[str]
        if book:
            books = [book]
        else:
            books = [r[0] for r in conn.execute("select distinct book from odds_snapshot order by book").fetchall()]

        if not books:
            print("No rows in odds_snapshot yet.")
            return

        for b in books:
            fetched_at = conn.execute(
                "select max(fetched_at) from odds_snapshot where book = ?",
                (b,),
            ).fetchone()[0]
            if not fetched_at:
                print(f"\nbook={b} (no rows)")
                continue

            total = conn.execute(
                "select count(*) from odds_snapshot where book = ? and fetched_at = ?",
                (b, fetched_at),
            ).fetchone()[0]

            rows = conn.execute(
                """
                select market, count(*) as n
                from odds_snapshot
                where book = ? and fetched_at = ?
                group by market
                order by n desc
                limit ?
                """,
                (b, fetched_at, int(top)),
            ).fetchall()

            print(f"\nbook={b} fetched_at={fetched_at} rows={total}")
            for m, n in rows:
                print(f"  {n:>6}  {m}")
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Debug: top markets for latest snapshot per book.")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite DB path (default: data/odds.db)")
    parser.add_argument("--top", type=int, default=20, help="Top N markets to print (default: 20)")
    parser.add_argument("--book", default="", help="Optional: single book (fortuna|chance|synot)")
    args = parser.parse_args(argv)

    b = args.book.strip() or None
    print_latest_market_counts(db_path=Path(args.db), top=int(args.top), book=b)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

