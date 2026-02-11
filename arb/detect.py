from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .arbitrage import detect_opportunities
from .best_odds import (
    CANONICAL_MARKETS,
    compute_ambiguity_drops,
    compute_best_odds,
    debug_chance_ou25_ambiguity_examples,
    debug_matched_event_staleness,
    debug_per_book_1x2_for_matched_events,
)
from .db import connect
from .event_matching import build_event_map
from .opportunities import insert_opportunities
from .reporting import load_event_summaries
from .schema import ensure_schema
from .util import SnapshotMode


def _configure_stdio() -> None:
    # Windows terminals often default to cp1252; avoid crashes on non-ASCII team names.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")  # type: ignore[attr-defined]
    except Exception:
        pass
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")  # type: ignore[attr-defined]
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()

    p = argparse.ArgumentParser(prog="python -m arb.detect", description="Offline football arbitrage detection (v1)")
    default_db = os.environ.get("ARB_DB_PATH") or str(Path("data") / "odds.db")
    p.add_argument("--db", default=default_db, help="Path to SQLite odds DB (default: data/odds.db or $ARB_DB_PATH)")
    p.add_argument("--since-minutes", type=int, default=None, help="Use a recent window instead of latest-per-book")
    p.add_argument("--top", type=int, default=5, help="Print top N opportunities")
    p.add_argument(
        "--report-distance",
        type=int,
        default=0,
        help="Print per-market top N closest-to-arb rows (implied_sum-1.0)",
    )
    p.add_argument("--stake", type=float, default=100.0, help="Total stake to split across selections (default: 100)")
    p.add_argument("--no-insert", action="store_true", help="Dry-run: do not insert into opportunities table")
    p.add_argument("--debug-drops", action="store_true", help="Print matching + ambiguity-drop counts for this run")
    args = p.parse_args(argv)

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"ERROR: DB not found: {db_path}", file=sys.stderr)
        return 2

    mode = SnapshotMode.latest_per_book() if args.since_minutes is None else SnapshotMode.since_minutes(int(args.since_minutes))

    conn = connect(db_path)
    try:
        ensure_schema(conn)

        stats = build_event_map(conn, mode=mode)
        drops = compute_ambiguity_drops(conn, mode=mode) if args.debug_drops else []
        best = compute_best_odds(conn, mode=mode)
        opps = detect_opportunities(best, total_stake=float(args.stake))

        matched_events = int(stats.matched_clusters)
        print(f"snapshot_mode={mode.mode}")
        if mode.mode == "since_minutes":
            print(f"since_minutes={mode.since_minutes}")
        print(f"books={stats.input_events_by_book}")
        print(f"events_total={stats.input_events_total} clusters_total={stats.clusters_total} matched_clusters={matched_events}")
        if args.debug_drops:
            matched_by_book = {b: int(stats.input_events_by_book.get(b, 0) - stats.unmatched_events_by_book.get(b, 0)) for b in stats.input_events_by_book}
            print(f"matched_events_by_book={matched_by_book}")
            print(f"unmatched_events_by_book={stats.unmatched_events_by_book}")
            if drops:
                print(
                    "ambiguous_event_markets_dropped="
                    + str(
                        [
                            {
                                "book": d.book,
                                "market": d.market,
                                "ambiguous": d.ambiguous_event_markets,
                                "candidates": d.candidate_event_markets,
                                "complete": d.complete_event_markets,
                            }
                            for d in drops
                        ]
                    )
                )
            else:
                print("ambiguous_event_markets_dropped=[]")

            # Extra diagnostics for the gate test (offline-only):
            # - Chance OU_2.5 ambiguity examples with raw market names (from raw_blobs)
            # - staleness / fetched_at drift between books for matched events
            # - per-book 1X2 odds for a few matched events + implied prob sums
            ou_dbg = debug_chance_ou25_ambiguity_examples(conn, mode=mode, limit=5)
            print("debug_chance_ou25_ambiguity_examples=" + json.dumps(ou_dbg, ensure_ascii=True, indent=2, default=str))

            stale = debug_matched_event_staleness(conn, mode=mode, limit=5)
            print("debug_matched_event_staleness=" + json.dumps(stale, ensure_ascii=True, indent=2, default=str))

            per_book_1x2 = debug_per_book_1x2_for_matched_events(conn, mode=mode, limit=5)
            print("debug_per_book_1x2_for_matched_events=" + json.dumps(per_book_1x2, ensure_ascii=True, indent=2, default=str))

        inserted = 0
        if not args.no_insert:
            insert_res = insert_opportunities(conn, opps, mode=mode, status="new")
            inserted = insert_res.inserted
        print(f"arbs_found={len(opps)} opportunities_inserted={inserted}")

        if stats.unmatched_events_by_book:
            print("top_unmatched_teams=" + str(stats.top_unmatched_teams[:10]))

        # Optional debug/report: show "how close" each matched event is to being an arb,
        # using best odds per selection across all books in the snapshot.
        report_n = int(args.report_distance or 0)
        if report_n > 0:
            # Index: (global_event_id, market) -> selection -> (book, odds)
            by_event_market: dict[tuple[str, str], dict[str, tuple[str, float]]] = {}
            for r in best:
                by_event_market.setdefault((r.global_event_id, r.market), {})[r.selection] = (str(r.best_book), float(r.best_odds_decimal))

            rows: list[dict[str, object]] = []
            for (gid, market), by_sel in by_event_market.items():
                required = CANONICAL_MARKETS.get(market)
                if not required:
                    continue
                if any(sel not in by_sel for sel in required):
                    continue

                implied_sum = 0.0
                for sel in required:
                    _book, odds = by_sel[sel]
                    implied_sum += 1.0 / float(odds)
                dist = float(implied_sum - 1.0)
                rows.append(
                    {
                        "global_event_id": gid,
                        "market": market,
                        "by_sel": by_sel,
                        "implied_sum": float(implied_sum),
                        "distance_to_arb": dist,
                    }
                )

            # Deterministic ordering: closest-to-arb first (lowest distance),
            # tie-break by (event_id, market) to stabilize output.
            rows.sort(key=lambda r: (str(r["market"]), float(r["distance_to_arb"]), str(r["global_event_id"])))

            # We'll print N rows per market so OU doesn't get hidden.
            by_market: dict[str, list[dict[str, object]]] = {}
            for r in rows:
                by_market.setdefault(str(r["market"]), []).append(r)

            selected: list[dict[str, object]] = []
            for market in sorted(CANONICAL_MARKETS.keys()):
                selected.extend((by_market.get(market) or [])[:report_n])

            ev_info = load_event_summaries(conn, [str(r["global_event_id"]) for r in selected])

            def fmt(sel: str, by_sel: dict[str, tuple[str, float]]) -> str:
                book, odds = by_sel[sel]
                return f"{odds:.3f}@{book}"

            print("")
            totals = {m: len(by_market.get(m) or []) for m in sorted(CANONICAL_MARKETS.keys())}
            totals_s = " ".join([f"{m}={totals[m]}" for m in totals])
            print(f"Distance-to-arb report (top {report_n} per market; rows_total {totals_s}):")
            print("distance_to_arb = implied_sum - 1.0 (negative means arb)")

            i = 1
            for market in sorted(CANONICAL_MARKETS.keys()):
                m_rows = (by_market.get(market) or [])[:report_n]
                print(f"-- {market} (showing {len(m_rows)} of {totals.get(market, 0)})")
                for r in m_rows:
                    gid = str(r["global_event_id"])
                    by_sel = r["by_sel"]
                    assert isinstance(by_sel, dict)
                    implied_sum = float(r["implied_sum"])
                    dist = float(r["distance_to_arb"])

                    ev = ev_info.get(gid) or {}
                    home = ev.get("home_norm", "?")
                    away = ev.get("away_norm", "?")
                    kickoff = ev.get("start_time_utc", "?")

                    if market == "1X2":
                        line = (
                            f"{i:03d} | {gid} | {home} vs {away} | kickoff={kickoff} | 1X2 | "
                            f"HOME={fmt('HOME', by_sel)} DRAW={fmt('DRAW', by_sel)} AWAY={fmt('AWAY', by_sel)} | "
                            f"implied_sum={implied_sum:.6f} distance_to_arb={dist:.6f}"
                        )
                    else:
                        line = (
                            f"{i:03d} | {gid} | {home} vs {away} | kickoff={kickoff} | OU_2.5 | "
                            f"OVER={fmt('OVER', by_sel)} UNDER={fmt('UNDER', by_sel)} | "
                            f"implied_sum={implied_sum:.6f} distance_to_arb={dist:.6f}"
                        )
                    print(line)
                    i += 1

        if not opps:
            return 0

        top_n = max(1, int(args.top))
        top = opps[:top_n]
        info = load_event_summaries(conn, [o.global_event_id for o in top])

        print("")
        print(f"Top {len(top)} opportunities:")
        for i, o in enumerate(top, start=1):
            ev = info.get(o.global_event_id) or {}
            home = ev.get("home_norm", "?")
            away = ev.get("away_norm", "?")
            kickoff = ev.get("start_time_utc", "?")

            # Compact but explicit output.
            parts = []
            for sel in sorted(o.odds_used.keys()):
                parts.append(f"{sel}:{o.books_used[sel]}@{o.odds_used[sel]:.3f} stake={o.stakes[sel]:.2f}")
            print(f"{i:02d}. {home} vs {away} kickoff={kickoff} market={o.market} arb={o.arb_percentage:.2f}%")
            print("    " + " | ".join(parts))

        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())

