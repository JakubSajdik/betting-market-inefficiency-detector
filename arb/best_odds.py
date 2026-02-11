from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .snapshot import snapshot_cte
from .util import SnapshotMode, parse_datetime_utc


CANONICAL_MARKETS: dict[str, tuple[str, ...]] = {
    "1X2": ("HOME", "DRAW", "AWAY"),
    "OU_2.5": ("OVER", "UNDER"),
}


@dataclass(frozen=True)
class BestOddsRow:
    global_event_id: str
    market: str
    selection: str
    best_odds_decimal: float
    best_book: str
    second_best_odds_decimal: float | None
    second_best_book: str | None


@dataclass(frozen=True)
class AmbiguityDrop:
    book: str
    market: str
    ambiguous_event_markets: int
    candidate_event_markets: int
    complete_event_markets: int


def compute_best_odds(conn: sqlite3.Connection, *, mode: SnapshotMode) -> list[BestOddsRow]:
    """
    Best odds per (global_event_id, market, selection) for the selected snapshot.

    Uses event_map to link odds_snapshot rows cross-book.
    """
    snap_cte, params = snapshot_cte(mode)

    # Paranoid canonicalization (source_market_id agnostic):
    # For each (book, source_event_id, market, selection) we accept the selection only if the snapshot
    # contains exactly one distinct odds value (MIN=MAX). Then we accept a (book, source_event_id, market)
    # only if ALL required selections exist after this de-duplication.
    sql = f"""
    WITH
    {snap_cte},
    req AS (
      SELECT '1X2' AS market, 3 AS req_n
      UNION ALL
      SELECT 'OU_2.5' AS market, 2 AS req_n
    ),
    canon_sel AS (
      SELECT
        s.book AS book,
        s.source_event_id AS source_event_id,
        s.market AS market,
        s.selection AS selection,
        MIN(s.odds_decimal) AS min_odds,
        MAX(s.odds_decimal) AS max_odds
      FROM snap s
      WHERE s.market IN ('1X2', 'OU_2.5')
        AND (
          (s.market = '1X2' AND s.selection IN ('HOME','DRAW','AWAY'))
          OR
          (s.market = 'OU_2.5' AND s.selection IN ('OVER','UNDER'))
        )
        AND s.odds_decimal IS NOT NULL
      GROUP BY s.book, s.source_event_id, s.market, s.selection
      HAVING MIN(s.odds_decimal) = MAX(s.odds_decimal)
    ),
    canon_ev_mkt AS (
      SELECT cs.book, cs.source_event_id, cs.market
      FROM canon_sel cs
      JOIN req r ON r.market = cs.market
      GROUP BY cs.book, cs.source_event_id, cs.market
      HAVING COUNT(DISTINCT cs.selection) = r.req_n
    ),
    canonical AS (
      SELECT cs.book, cs.source_event_id, cs.market, cs.selection, cs.max_odds AS odds_decimal
      FROM canon_sel cs
      JOIN canon_ev_mkt em
        ON em.book = cs.book
       AND em.source_event_id = cs.source_event_id
       AND em.market = cs.market
    ),
    joined AS (
      SELECT
        em.global_event_id AS global_event_id,
        c.market AS market,
        c.selection AS selection,
        c.odds_decimal AS odds_decimal,
        c.book AS book
      FROM canonical c
      JOIN event_map em
        ON em.book = c.book AND em.source_event_id = c.source_event_id
    ),
    ranked AS (
      SELECT
        global_event_id, market, selection, odds_decimal, book,
        ROW_NUMBER() OVER (
          PARTITION BY global_event_id, market, selection
          ORDER BY odds_decimal DESC, book ASC
        ) AS rn
      FROM joined
    )
    SELECT
      r1.global_event_id,
      r1.market,
      r1.selection,
      r1.odds_decimal AS best_odds_decimal,
      r1.book AS best_book,
      r2.odds_decimal AS second_best_odds_decimal,
      r2.book AS second_best_book
    FROM ranked r1
    LEFT JOIN ranked r2
      ON r2.global_event_id = r1.global_event_id
     AND r2.market = r1.market
     AND r2.selection = r1.selection
     AND r2.rn = 2
    WHERE r1.rn = 1
    ORDER BY r1.global_event_id, r1.market, r1.selection
    """

    rows = conn.execute(sql, tuple(params)).fetchall()

    out: list[BestOddsRow] = []
    for r in rows:
        out.append(
            BestOddsRow(
                global_event_id=str(r["global_event_id"]),
                market=str(r["market"]),
                selection=str(r["selection"]),
                best_odds_decimal=float(r["best_odds_decimal"]),
                best_book=str(r["best_book"]),
                second_best_odds_decimal=(float(r["second_best_odds_decimal"]) if r["second_best_odds_decimal"] is not None else None),
                second_best_book=(str(r["second_best_book"]) if r["second_best_book"] is not None else None),
            )
        )
    return out


def compute_ambiguity_drops(conn: sqlite3.Connection, *, mode: SnapshotMode) -> list[AmbiguityDrop]:
    """
    Debug helper: count how many (book, source_event_id, market) were dropped due to ambiguity.

    "Ambiguity" means: for a required selection, the snapshot contains multiple distinct odds values
    for the same (book, event, market, selection). In that case we drop the whole (book, event, market)
    from canonical consumption.
    """
    snap_cte, params = snapshot_cte(mode)
    sql = f"""
    WITH
    {snap_cte},
    req AS (
      SELECT '1X2' AS market, 3 AS req_n
      UNION ALL
      SELECT 'OU_2.5' AS market, 2 AS req_n
    ),
    sel_stats AS (
      SELECT
        s.book AS book,
        s.source_event_id AS source_event_id,
        s.market AS market,
        s.selection AS selection,
        MIN(s.odds_decimal) AS min_odds,
        MAX(s.odds_decimal) AS max_odds
      FROM snap s
      WHERE s.market IN ('1X2', 'OU_2.5')
        AND (
          (s.market = '1X2' AND s.selection IN ('HOME','DRAW','AWAY'))
          OR
          (s.market = 'OU_2.5' AND s.selection IN ('OVER','UNDER'))
        )
        AND s.odds_decimal IS NOT NULL
      GROUP BY s.book, s.source_event_id, s.market, s.selection
    ),
    ambiguous_ev_mkt AS (
      SELECT DISTINCT book, source_event_id, market
      FROM sel_stats
      WHERE min_odds != max_odds
    ),
    canon_sel AS (
      SELECT *
      FROM sel_stats
      WHERE min_odds = max_odds
    ),
    canon_ev_mkt AS (
      SELECT cs.book, cs.source_event_id, cs.market
      FROM canon_sel cs
      JOIN req r ON r.market = cs.market
      GROUP BY cs.book, cs.source_event_id, cs.market
      HAVING COUNT(DISTINCT cs.selection) = r.req_n
    ),
    cand_ev_mkt AS (
      SELECT DISTINCT s.book AS book, s.source_event_id AS source_event_id, s.market AS market
      FROM snap s
      WHERE s.market IN ('1X2', 'OU_2.5')
        AND (
          (s.market = '1X2' AND s.selection IN ('HOME','DRAW','AWAY'))
          OR
          (s.market = 'OU_2.5' AND s.selection IN ('OVER','UNDER'))
        )
    )
    SELECT
      c.book AS book,
      c.market AS market,
      COALESCE(a.ambiguous_n, 0) AS ambiguous_event_markets,
      COALESCE(cand.cand_n, 0) AS candidate_event_markets,
      COALESCE(ok.ok_n, 0) AS complete_event_markets
    FROM (
      SELECT DISTINCT book, market FROM cand_ev_mkt
    ) c
    LEFT JOIN (
      SELECT book, market, COUNT(*) AS ambiguous_n
      FROM ambiguous_ev_mkt
      GROUP BY book, market
    ) a ON a.book = c.book AND a.market = c.market
    LEFT JOIN (
      SELECT book, market, COUNT(*) AS cand_n
      FROM cand_ev_mkt
      GROUP BY book, market
    ) cand ON cand.book = c.book AND cand.market = c.market
    LEFT JOIN (
      SELECT book, market, COUNT(*) AS ok_n
      FROM canon_ev_mkt
      GROUP BY book, market
    ) ok ON ok.book = c.book AND ok.market = c.market
    ORDER BY c.book, c.market
    """
    rows = conn.execute(sql, tuple(params)).fetchall()
    out: list[AmbiguityDrop] = []
    for r in rows:
        out.append(
            AmbiguityDrop(
                book=str(r["book"]),
                market=str(r["market"]),
                ambiguous_event_markets=int(r["ambiguous_event_markets"]),
                candidate_event_markets=int(r["candidate_event_markets"]),
                complete_event_markets=int(r["complete_event_markets"]),
            )
        )
    return out


def debug_chance_ou25_ambiguity_examples(
    conn: sqlite3.Connection,
    *,
    mode: SnapshotMode,
    limit: int = 5,
) -> list[dict[str, object]]:
    """
    Diagnostics only: return up to `limit` ambiguous Chance OU_2.5 cases with raw details.

    Note: `odds_snapshot` doesn't persist raw market_name/selection_name, but the pipeline
    stores raw payloads in `raw_blobs`. We join via (book, fetched_at) and index into the
    raw JSON by (event_id, market_key).
    """
    snap_cte, params = snapshot_cte(mode)

    # 1) Find ambiguous Chance OU_2.5 events in the selected snapshot window.
    sql_ev = f"""
    WITH
    {snap_cte},
    sel_stats AS (
      SELECT
        s.source_event_id AS source_event_id,
        s.selection AS selection,
        MIN(s.odds_decimal) AS min_odds,
        MAX(s.odds_decimal) AS max_odds
      FROM snap s
      WHERE s.book = 'chance'
        AND s.market = 'OU_2.5'
        AND s.selection IN ('OVER', 'UNDER')
        AND s.odds_decimal IS NOT NULL
      GROUP BY s.source_event_id, s.selection
    ),
    ambiguous_events AS (
      SELECT DISTINCT source_event_id
      FROM sel_stats
      WHERE min_odds != max_odds
    )
    SELECT
      s.source_event_id AS source_event_id,
      MIN(s.start_time_utc) AS kickoff_utc,
      MAX(s.fetched_at) AS latest_fetched_at,
      COUNT(DISTINCT s.fetched_at) AS fetched_at_distinct,
      COUNT(DISTINCT s.source_market_id) AS source_market_id_distinct
    FROM snap s
    JOIN ambiguous_events a ON a.source_event_id = s.source_event_id
    WHERE s.book = 'chance' AND s.market = 'OU_2.5' AND s.selection IN ('OVER','UNDER')
    GROUP BY s.source_event_id
    ORDER BY source_market_id_distinct DESC, fetched_at_distinct DESC, s.source_event_id ASC
    LIMIT ?
    """
    ev_rows = conn.execute(sql_ev, (*params, int(limit))).fetchall()
    if not ev_rows:
        return []

    # Helper: load raw blob for chance@fetched_at and build an index for lookup.
    def _raw_index_for(book: str, fetched_at: str) -> dict[tuple[str, str], dict[str, object]]:
        raw_row = conn.execute(
            "SELECT raw_json_text FROM raw_blobs WHERE book = ? AND fetched_at = ? ORDER BY id DESC LIMIT 1",
            (book, fetched_at),
        ).fetchone()

        raw_obj: object | None = None
        if raw_row is not None:
            try:
                raw_obj = json.loads(str(raw_row["raw_json_text"]))
            except Exception:
                raw_obj = None

        # Fallback: pipeline may truncate raw_blobs (making it invalid JSON). If so,
        # attempt to read the latest saved sample, which is full JSON.
        if raw_obj is None:
            try:
                root = Path(__file__).resolve().parents[1]
                sample_path = root / "pipeline" / "samples" / f"{book}.json"
                if sample_path.exists():
                    raw_obj = json.loads(sample_path.read_text(encoding="utf-8"))
            except Exception:
                raw_obj = None

        if raw_obj is None:
            return {}

        odds = raw_obj.get("odds") if isinstance(raw_obj, dict) else None
        if not isinstance(odds, list):
            return {}

        idx: dict[tuple[str, str], dict[str, object]] = {}
        for r in odds:
            if not isinstance(r, dict):
                continue
            ev_id = str(r.get("event_id") or "")
            mk = r.get("market_key") or r.get("marketKey") or ""
            mk_s = str(mk)
            if not ev_id or not mk_s:
                continue
            key = (ev_id, mk_s)
            item = idx.get(key)
            if item is None:
                item = {
                    "market_name": r.get("market_name"),
                    "starts_at_utc": r.get("starts_at_utc") or r.get("startsAtUtc"),
                    "selection_labels": set(),
                }
                idx[key] = item
            sel = r.get("selection_name") or r.get("selectionName")
            if sel is not None and isinstance(item.get("selection_labels"), set):
                item["selection_labels"].add(str(sel))
        # Convert sets to sorted lists for JSON-ability.
        for v in idx.values():
            if isinstance(v.get("selection_labels"), set):
                v["selection_labels"] = sorted(v["selection_labels"])  # type: ignore[assignment]
        return idx

    out: list[dict[str, object]] = []
    for ev in ev_rows:
        source_event_id = str(ev["source_event_id"])
        kickoff_utc = str(ev["kickoff_utc"])
        latest_fetched_at = str(ev["latest_fetched_at"])
        idx = _raw_index_for("chance", latest_fetched_at)

        sql_rows = f"""
        WITH {snap_cte}
        SELECT fetched_at, source_market_id, selection, odds_decimal
        FROM snap
        WHERE book = 'chance'
          AND source_event_id = ?
          AND market = 'OU_2.5'
          AND selection IN ('OVER','UNDER')
          AND odds_decimal IS NOT NULL
        ORDER BY fetched_at DESC, source_market_id ASC, selection ASC, odds_decimal DESC
        """
        rows = conn.execute(sql_rows, (*params, source_event_id)).fetchall()

        # Group by source_market_id for nicer output.
        by_mkt: dict[str, dict[str, object]] = {}
        for r in rows:
            smid = str(r["source_market_id"] or "")
            if not smid:
                smid = "<NULL>"
            obj = by_mkt.setdefault(
                smid,
                {
                    "source_market_id": smid,
                    "raw_market_name": None,
                    "period": None,
                    "selection_labels": [],
                    "odds_by_selection": defaultdict(list),
                },
            )
            sel = str(r["selection"])
            obj["odds_by_selection"][sel].append(float(r["odds_decimal"]))  # type: ignore[index]

        # Enrich with raw market_name + labels (best-effort).
        for smid, obj in by_mkt.items():
            if smid in {"<NULL>", ""}:
                continue
            raw = idx.get((source_event_id, smid)) or {}
            mname = raw.get("market_name")
            obj["raw_market_name"] = str(mname) if mname is not None else None
            labels = raw.get("selection_labels")
            obj["selection_labels"] = labels if isinstance(labels, list) else []

            m_low = (str(mname) if mname is not None else "").lower()
            if "pol" in m_low and ("1." in m_low or "1 " in m_low or "1st" in m_low):
                obj["period"] = "1H"
            elif "zapase" in m_low or "z\u00e1pase" in m_low or "match" in m_low:
                obj["period"] = "FT"
            else:
                obj["period"] = "UNKNOWN"

        out.append(
            {
                "book": "chance",
                "market": "OU_2.5",
                "source_event_id": source_event_id,
                "kickoff_utc": kickoff_utc,
                "latest_fetched_at": latest_fetched_at,
                "fetched_at_distinct_in_window": int(ev["fetched_at_distinct"]),
                "source_market_id_distinct_in_window": int(ev["source_market_id_distinct"]),
                "sources": list(by_mkt.values()),
            }
        )
    return out


def debug_per_book_1x2_for_matched_events(
    conn: sqlite3.Connection,
    *,
    mode: SnapshotMode,
    limit: int = 5,
) -> list[dict[str, object]]:
    """
    Diagnostics only: for events where both Fortuna and Chance appear in event_map and have
    1X2 in the snapshot, return per-book odds and implied probability sums.

    We intentionally use the latest fetched_at per book within the snapshot to avoid
    `since_minutes` windows marking normal odds movement as "ambiguity".
    """
    snap_cte, params = snapshot_cte(mode)
    sql = f"""
    WITH
    {snap_cte},
    latest AS (
      SELECT book, MAX(fetched_at) AS fetched_at
      FROM snap
      GROUP BY book
    ),
    snap1 AS (
      SELECT s.*
      FROM snap s
      JOIN latest l ON l.book = s.book AND l.fetched_at = s.fetched_at
    ),
    flt AS (
      SELECT book, source_event_id, selection, odds_decimal
      FROM snap1
      WHERE market = '1X2'
        AND selection IN ('HOME','DRAW','AWAY')
        AND book IN ('fortuna','chance')
        AND odds_decimal IS NOT NULL
    ),
    best_sel AS (
      SELECT book, source_event_id, selection, MAX(odds_decimal) AS odds_decimal
      FROM flt
      GROUP BY book, source_event_id, selection
    ),
    complete AS (
      SELECT book, source_event_id
      FROM best_sel
      GROUP BY book, source_event_id
      HAVING COUNT(DISTINCT selection) = 3
    ),
    joined AS (
      SELECT em.global_event_id AS global_event_id, bs.book AS book, bs.selection AS selection, bs.odds_decimal AS odds_decimal
      FROM best_sel bs
      JOIN complete c ON c.book = bs.book AND c.source_event_id = bs.source_event_id
      JOIN event_map em ON em.book = bs.book AND em.source_event_id = bs.source_event_id
    ),
    both_books AS (
      SELECT global_event_id
      FROM joined
      GROUP BY global_event_id
      HAVING COUNT(DISTINCT book) = 2
    )
    SELECT global_event_id, book, selection, odds_decimal
    FROM joined
    WHERE global_event_id IN (SELECT global_event_id FROM both_books)
    ORDER BY global_event_id ASC, book ASC, selection ASC
    LIMIT ?
    """
    rows = conn.execute(sql, (*params, int(limit) * 6)).fetchall()
    if not rows:
        return []

    grouped: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        gid = str(r["global_event_id"])
        book = str(r["book"])
        sel = str(r["selection"])
        grouped[gid][book][sel] = float(r["odds_decimal"])

    out: list[dict[str, object]] = []
    for gid, per_book in list(grouped.items())[: int(limit)]:
        obj: dict[str, object] = {"global_event_id": gid}
        for book in ("fortuna", "chance"):
            odds = per_book.get(book) or {}
            home = float(odds.get("HOME") or 0.0)
            draw = float(odds.get("DRAW") or 0.0)
            away = float(odds.get("AWAY") or 0.0)
            inv_sum = None
            if home > 0 and draw > 0 and away > 0:
                inv_sum = (1.0 / home) + (1.0 / draw) + (1.0 / away)
            obj[book] = {"HOME": home or None, "DRAW": draw or None, "AWAY": away or None, "implied_prob_sum": inv_sum}
        out.append(obj)
    return out


def debug_matched_event_staleness(
    conn: sqlite3.Connection,
    *,
    mode: SnapshotMode,
    limit: int = 5,
) -> list[dict[str, object]]:
    """
    Diagnostics only: for a few matched global_event_ids (>=2 books), show per-book fetched_at
    and the max delta between books.
    """
    snap_cte, params = snapshot_cte(mode)
    sql = f"""
    WITH
    {snap_cte},
    fa AS (
      SELECT em.global_event_id AS global_event_id, s.book AS book, MAX(s.fetched_at) AS fetched_at
      FROM snap s
      JOIN event_map em ON em.book = s.book AND em.source_event_id = s.source_event_id
      GROUP BY em.global_event_id, s.book
    ),
    matched AS (
      SELECT global_event_id
      FROM fa
      GROUP BY global_event_id
      HAVING COUNT(DISTINCT book) >= 2
      ORDER BY global_event_id ASC
      LIMIT ?
    )
    SELECT fa.global_event_id, fa.book, fa.fetched_at
    FROM fa
    WHERE fa.global_event_id IN (SELECT global_event_id FROM matched)
    ORDER BY fa.global_event_id ASC, fa.book ASC
    """
    rows = conn.execute(sql, (*params, int(limit))).fetchall()
    by_gid: dict[str, dict[str, str]] = defaultdict(dict)
    for r in rows:
        by_gid[str(r["global_event_id"])][str(r["book"])] = str(r["fetched_at"])

    out: list[dict[str, object]] = []
    for gid, fa_map in by_gid.items():
        dts = [parse_datetime_utc(v) for v in fa_map.values() if v]
        max_delta_s = None
        if len(dts) >= 2:
            max_delta_s = int((max(dts) - min(dts)).total_seconds())
        out.append({"global_event_id": gid, "fetched_at_by_book": dict(sorted(fa_map.items())), "max_delta_seconds": max_delta_s})
    return out

