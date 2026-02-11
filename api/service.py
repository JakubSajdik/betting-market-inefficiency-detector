from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from . import schemas
from .db import fetch_all, fetch_one
from .markets import MARKETS, compute_implied_sum, distance_to_arb
from .settings import settings


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_z(s: str) -> datetime:
    # Examples in DB: 2026-02-11T11:45:50Z
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _fmt_iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _anchor_iso(conn) -> str | None:
    """
    Anchor "live-ish" windows to the DB's latest snapshot.

    This makes demo/portfolio mode stable: even if the DB was collected hours/days
    ago, a lookback window like 240 minutes still returns results.
    """
    r = fetch_one(conn, "SELECT MAX(fetched_at) AS m FROM odds_snapshot")
    if not r or r["m"] is None:
        return None
    return str(r["m"])


def _cutoff_iso(conn, since_minutes: int) -> str:
    anchor = _anchor_iso(conn)
    if anchor:
        dt = _parse_iso_z(anchor) - timedelta(minutes=int(since_minutes))
        return _fmt_iso_z(dt)
    dt = _utc_now() - timedelta(minutes=int(since_minutes))
    return _fmt_iso_z(dt)


def get_counts(conn) -> schemas.HealthCounts:
    def c(table: str) -> int:
        r = fetch_one(conn, f"SELECT COUNT(*) AS n FROM {table}")
        return int(r["n"]) if r else 0

    return schemas.HealthCounts(
        fetch_runs=c("fetch_runs"),
        raw_blobs=c("raw_blobs"),
        odds_snapshot=c("odds_snapshot"),
        event_map=c("event_map"),
        opportunities=c("opportunities"),
    )


def latest_fetch_runs(conn) -> dict[str, schemas.FetchRunSummary]:
    rows = fetch_all(
        conn,
        """
        SELECT fr.*
        FROM fetch_runs fr
        JOIN (
          SELECT book, MAX(id) AS max_id
          FROM fetch_runs
          GROUP BY book
        ) x
        ON x.book = fr.book AND x.max_id = fr.id
        ORDER BY fr.book
        """,
    )
    out: dict[str, schemas.FetchRunSummary] = {}
    excluded = settings.excluded_books_set()
    for r in rows:
        book = str(r["book"])
        if book in excluded:
            continue
        out[book] = schemas.FetchRunSummary(
            id=int(r["id"]),
            book=book,
            started_at=str(r["started_at"]),
            finished_at=(str(r["finished_at"]) if r["finished_at"] is not None else None),
            status=str(r["status"]),
            raw_count=int(r["raw_count"]),
            normalized_count=int(r["normalized_count"]),
            duration_seconds=(float(r["duration_seconds"]) if r["duration_seconds"] is not None else None),
            error=(str(r["error"]) if r["error"] is not None and str(r["error"]).strip() else None),
        )
    return out


def books(conn, *, online_within_minutes: int) -> list[schemas.BookStatus]:
    # "present books" are those with any snapshots.
    last_seen = fetch_all(
        conn,
        """
        SELECT book, MAX(fetched_at) AS last_seen_at
        FROM odds_snapshot
        GROUP BY book
        ORDER BY book
        """,
    )
    last_runs = latest_fetch_runs(conn)
    excluded = settings.excluded_books_set()

    # Anchor "online" to latest snapshot time for stable demos.
    anchor = _anchor_iso(conn)
    if anchor:
        cutoff_iso = _fmt_iso_z(_parse_iso_z(anchor) - timedelta(minutes=int(online_within_minutes)))
    else:
        cutoff_iso = _fmt_iso_z(_utc_now() - timedelta(minutes=int(online_within_minutes)))

    out: list[schemas.BookStatus] = []
    for r in last_seen:
        book = str(r["book"])
        if book in excluded:
            continue
        last_seen_at = (str(r["last_seen_at"]) if r["last_seen_at"] is not None else None)
        online = bool(last_seen_at and last_seen_at >= cutoff_iso)
        out.append(
            schemas.BookStatus(
                book=book,
                last_seen_at=last_seen_at,
                online=online,
                last_fetch_run=last_runs.get(book),
            )
        )
    return out


def events(conn, *, since_minutes: int) -> list[schemas.EventSummary]:
    cutoff = _cutoff_iso(conn, since_minutes)
    excluded = sorted(settings.excluded_books_set())
    exclude_clause = ""
    params: list[object] = [cutoff]
    if excluded:
        placeholders = ", ".join(["?"] * len(excluded))
        exclude_clause = f" AND book NOT IN ({placeholders})"
        params.extend(excluded)
    rows = fetch_all(
        conn,
        f"""
        WITH recent AS (
          SELECT DISTINCT book, source_event_id, fetched_at
          FROM odds_snapshot
          WHERE fetched_at >= ?{exclude_clause}
        )
        SELECT
          em.global_event_id AS event_id,
          MIN(em.sport) AS sport,
          MAX(em.league) AS league,
          MIN(em.home_norm) AS home,
          MIN(em.away_norm) AS away,
          MIN(em.start_time_utc) AS kickoff_utc,
          COUNT(DISTINCT em.book) AS books_count,
          GROUP_CONCAT(DISTINCT em.book) AS books_csv,
          MAX(r.fetched_at) AS last_update_utc
        FROM event_map em
        JOIN recent r
          ON r.book = em.book AND r.source_event_id = em.source_event_id
        GROUP BY em.global_event_id
        ORDER BY last_update_utc DESC
        """,
        params,
    )
    out: list[schemas.EventSummary] = []
    for r in rows:
        books_list = [b for b in str(r["books_csv"] or "").split(",") if b]
        out.append(
            schemas.EventSummary(
                event_id=str(r["event_id"]),
                sport=str(r["sport"]),
                league=(str(r["league"]) if r["league"] is not None and str(r["league"]).strip() else None),
                home=str(r["home"]),
                away=str(r["away"]),
                kickoff_utc=str(r["kickoff_utc"]),
                books_count=int(r["books_count"]),
                books=sorted(set(books_list)),
                last_update_utc=str(r["last_update_utc"]),
            )
        )
    return out


def _event_meta(conn, event_id: str) -> schemas.EventSummary | None:
    r = fetch_one(
        conn,
        """
        SELECT
          global_event_id AS event_id,
          MIN(sport) AS sport,
          MAX(league) AS league,
          MIN(home_norm) AS home,
          MIN(away_norm) AS away,
          MIN(start_time_utc) AS kickoff_utc,
          COUNT(DISTINCT book) AS books_count,
          GROUP_CONCAT(DISTINCT book) AS books_csv,
          MAX(updated_at_utc) AS last_update_utc
        FROM event_map
        WHERE global_event_id = ?
        GROUP BY global_event_id
        """,
        (event_id,),
    )
    if not r:
        return None
    books_list = [b for b in str(r["books_csv"] or "").split(",") if b]
    return schemas.EventSummary(
        event_id=str(r["event_id"]),
        sport=str(r["sport"]),
        league=(str(r["league"]) if r["league"] is not None and str(r["league"]).strip() else None),
        home=str(r["home"]),
        away=str(r["away"]),
        kickoff_utc=str(r["kickoff_utc"]),
        books_count=int(r["books_count"]),
        books=sorted(set(books_list)),
        last_update_utc=str(r["last_update_utc"]),
    )


def odds_for_event_market(
    conn,
    *,
    event_id: str,
    market: str,
    sparkline_points: int = 0,
) -> schemas.OddsResponse | None:
    spec = MARKETS.get(market)
    if not spec:
        return None

    event = _event_meta(conn, event_id)
    if not event:
        return None

    # Determine the book/source_event_id pairs for this matched event.
    pairs = fetch_all(
        conn,
        "SELECT book, source_event_id FROM event_map WHERE global_event_id = ? ORDER BY book",
        (event_id,),
    )
    if not pairs:
        return None
    excluded = settings.excluded_books_set()
    if excluded:
        pairs = [p for p in pairs if str(p["book"]) not in excluded]
        if not pairs:
            return None

    # Fetch snapshots for just those pairs and this market (including aliases).
    # NOTE: we keep selection filter broad, then we only show outcomes from spec.outcomes.
    pair_where = " OR ".join(["(book = ? AND source_event_id = ?)"] * len(pairs))
    params: list[object] = []
    for p in pairs:
        params.extend([str(p["book"]), str(p["source_event_id"])])

    market_in = ", ".join(["?"] * len(spec.aliases))
    params.extend(spec.aliases)

    sql = f"""
    SELECT book, market, selection, odds_decimal, fetched_at
    FROM odds_snapshot
    WHERE ({pair_where})
      AND market IN ({market_in})
    ORDER BY fetched_at DESC, id DESC
    """
    rows = fetch_all(conn, sql, params)

    # Group into per-book latest snapshot per selection, plus optional movement.
    latest_by_book: dict[str, dict[str, float]] = defaultdict(dict)
    latest_time_by_book: dict[str, str] = {}
    movement: dict[str, dict[str, list[schemas.OddsPoint]]] = defaultdict(lambda: defaultdict(list))

    for r in rows:
        book = str(r["book"])
        sel = str(r["selection"])
        if sel not in spec.outcomes:
            continue

        fetched_at = str(r["fetched_at"])
        odds = float(r["odds_decimal"])

        # First row we see per (book, selection) is the latest due to ORDER BY.
        if sel not in latest_by_book[book]:
            latest_by_book[book][sel] = odds
            latest_time_by_book.setdefault(book, fetched_at)

        if sparkline_points > 0:
            pts = movement[book][sel]
            if len(pts) < sparkline_points:
                pts.append(schemas.OddsPoint(t=fetched_at, v=odds))

    # Movement currently captured latest->older; flip to chronological.
    movement_out: dict[str, dict[str, list[schemas.OddsPoint]]] = {}
    if sparkline_points > 0:
        for book, by_sel in movement.items():
            movement_out[book] = {}
            for sel, pts in by_sel.items():
                movement_out[book][sel] = list(reversed(pts))

    per_book: list[schemas.BookOdds] = []
    for book in sorted(latest_by_book.keys()):
        per_book.append(
            schemas.BookOdds(
                book=book,
                fetched_at_utc=latest_time_by_book.get(book),
                selections=latest_by_book[book],
                movement=(movement_out.get(book) if sparkline_points > 0 else None),
            )
        )

    # Compute best odds and monitoring metric.
    best: list[schemas.BestSelection] = []
    best_by_sel: dict[str, tuple[float, str]] = {}
    for sel in spec.outcomes:
        cur_best: tuple[float, str] | None = None
        for b in per_book:
            if sel in b.selections:
                v = float(b.selections[sel])
                if cur_best is None or v > cur_best[0]:
                    cur_best = (v, b.book)
        if cur_best is not None:
            best_by_sel[sel] = cur_best
            best.append(schemas.BestSelection(selection=sel, odds_decimal=cur_best[0], book=cur_best[1]))

    implied = compute_implied_sum({s: v for s, (v, _) in best_by_sel.items()} if best_by_sel else {})
    dist, is_arb = distance_to_arb(implied)
    if implied is None or dist is None:
        implied = 0.0
        dist = 0.0
        is_arb = False

    return schemas.OddsResponse(
        event=event,
        market=spec.market,
        outcomes=spec.outcomes,
        per_book=per_book,
        best=best,
        metric=schemas.MarketMetric(implied_sum=implied, distance_to_arb=dist, is_arb=is_arb),
    )


def near_arbs(conn, *, since_minutes: int, limit: int) -> schemas.NearArbResponse:
    cutoff = _cutoff_iso(conn, since_minutes)
    excluded = sorted(settings.excluded_books_set())
    exclude_clause = ""
    params: list[object] = [cutoff]
    if excluded:
        placeholders = ", ".join(["?"] * len(excluded))
        exclude_clause = f" AND os.book NOT IN ({placeholders})"
        params.extend(excluded)

    # Pull "latest per book" for supported markets inside the window, then compute best.
    all_aliases = sorted({a for spec in MARKETS.values() for a in spec.aliases})
    market_in = ", ".join(["?"] * len(all_aliases))
    params.extend(all_aliases)

    rows = fetch_all(
        conn,
        f"""
        WITH recent AS (
          SELECT
            em.global_event_id,
            em.sport,
            em.league,
            em.home_norm AS home,
            em.away_norm AS away,
            em.start_time_utc AS kickoff_utc,
            os.book,
            os.market,
            os.selection,
            os.odds_decimal,
            os.fetched_at,
            os.id
          FROM odds_snapshot os
          JOIN event_map em
            ON em.book = os.book AND em.source_event_id = os.source_event_id
          WHERE os.fetched_at >= ?
            {exclude_clause}
            AND os.market IN ({market_in})
        ),
        latest_per_book AS (
          SELECT
            *,
            ROW_NUMBER() OVER (
              PARTITION BY global_event_id, book, market, selection
              ORDER BY fetched_at DESC, id DESC
            ) AS rn
          FROM recent
        ),
        latest AS (
          SELECT * FROM latest_per_book WHERE rn = 1
        )
        SELECT
          global_event_id,
          MIN(sport) AS sport,
          MAX(league) AS league,
          MIN(home) AS home,
          MIN(away) AS away,
          MIN(kickoff_utc) AS kickoff_utc,
          market,
          selection,
          MAX(odds_decimal) AS best_odds,
          -- pick a deterministic book among ties
          MIN(CASE WHEN odds_decimal = (SELECT MAX(odds_decimal) FROM latest l2
                                       WHERE l2.global_event_id = latest.global_event_id
                                         AND l2.market = latest.market
                                         AND l2.selection = latest.selection)
                   THEN book ELSE NULL END) AS best_book,
          MAX(fetched_at) AS last_update_utc
        FROM latest
        GROUP BY global_event_id, market, selection
        """,
        params,
    )

    # Map aliases back to canonical market keys.
    alias_to_canon: dict[str, str] = {}
    for canon, spec in MARKETS.items():
        for a in spec.aliases:
            alias_to_canon[a] = canon

    grouped: dict[tuple[str, str], dict[str, object]] = {}
    for r in rows:
        gid = str(r["global_event_id"])
        market_alias = str(r["market"])
        canon = alias_to_canon.get(market_alias, market_alias)
        key = (gid, canon)
        if key not in grouped:
            grouped[key] = {
                "event_id": gid,
                "market": canon,
                "sport": str(r["sport"]),
                "league": (str(r["league"]) if r["league"] is not None and str(r["league"]).strip() else None),
                "home": str(r["home"]),
                "away": str(r["away"]),
                "kickoff_utc": str(r["kickoff_utc"]),
                "last_update_utc": str(r["last_update_utc"]),
                "best": {},
            }
        else:
            # last_update_utc is max across selections
            if str(r["last_update_utc"]) > str(grouped[key]["last_update_utc"]):
                grouped[key]["last_update_utc"] = str(r["last_update_utc"])

        grouped[key]["best"][str(r["selection"])] = (float(r["best_odds"]), str(r["best_book"] or ""))

    computed: list[schemas.NearArbRow] = []
    for (gid, canon), g in grouped.items():
        spec = MARKETS.get(canon)
        if not spec:
            continue

        # Require full outcome coverage for the metric to be meaningful.
        best_map: dict[str, tuple[float, str]] = dict(g["best"])
        if any(o not in best_map for o in spec.outcomes):
            continue

        implied = compute_implied_sum({o: best_map[o][0] for o in spec.outcomes})
        dist, is_arb = distance_to_arb(implied)
        if implied is None or dist is None:
            continue

        best_list = [
            schemas.BestSelection(selection=o, odds_decimal=best_map[o][0], book=best_map[o][1]) for o in spec.outcomes
        ]
        computed.append(
            schemas.NearArbRow(
                event_id=str(g["event_id"]),
                market=canon,
                sport=str(g["sport"]),
                league=g["league"],
                home=str(g["home"]),
                away=str(g["away"]),
                kickoff_utc=str(g["kickoff_utc"]),
                last_update_utc=str(g["last_update_utc"]),
                implied_sum=float(implied),
                distance_to_arb=float(dist),
                is_arb=bool(is_arb),
                best=best_list,
            )
        )

    computed.sort(key=lambda r: (r.distance_to_arb, r.implied_sum, r.last_update_utc), reverse=False)
    return schemas.NearArbResponse(since_minutes=since_minutes, limit=limit, rows=computed[: int(limit)])

