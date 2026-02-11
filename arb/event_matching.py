from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta

from .snapshot import snapshot_cte
from .util import SnapshotMode, isoformat_z, parse_datetime_utc, round_dt_to_nearest_5min, sha1_hex, utc_now


@dataclass(frozen=True)
class EventRow:
    book: str
    source_event_id: str
    sport: str
    league: str | None
    home_norm: str
    away_norm: str
    start_time_utc: str  # ISO text as stored in DB

    def start_dt(self):
        return parse_datetime_utc(self.start_time_utc)


@dataclass(frozen=True)
class EventMapStats:
    snapshot_mode: str
    input_events_total: int
    input_events_by_book: dict[str, int]
    clusters_total: int
    matched_clusters: int
    unmatched_events_by_book: dict[str, int]
    top_unmatched_teams: list[tuple[str, int]]


def _global_event_id(*, sport: str, home_norm: str, away_norm: str, kickoff_rounded_5min_iso: str) -> str:
    raw = f"{sport}|{home_norm}|{away_norm}|{kickoff_rounded_5min_iso}"
    return sha1_hex(raw)


def _cluster_events(events: list[EventRow], *, max_diff_minutes: int = 10) -> list[list[EventRow]]:
    """
    Cluster sorted events by time proximity within a team+sport key.

    Paranoid choice: we use an anchor-based window to avoid chaining (A within 10 of B
    and B within 10 of C does NOT imply A within 10 of C).
    """
    if not events:
        return []
    max_diff = timedelta(minutes=int(max_diff_minutes))
    events_sorted = sorted(events, key=lambda e: e.start_dt())

    clusters: list[list[EventRow]] = []
    i = 0
    while i < len(events_sorted):
        anchor_dt = events_sorted[i].start_dt()
        cluster = [events_sorted[i]]
        j = i + 1
        while j < len(events_sorted):
            dt = events_sorted[j].start_dt()
            if dt - anchor_dt <= max_diff:
                cluster.append(events_sorted[j])
                j += 1
                continue
            break
        clusters.append(cluster)
        i = j
    return clusters


def build_event_map(conn: sqlite3.Connection, *, mode: SnapshotMode) -> EventMapStats:
    """
    Build/update event_map based on the selected snapshot.

    V1 strict matching:
    - same sport
    - same home_norm & away_norm (direction preserved)
    - abs(start_time difference) <= 10 minutes

    False negatives are OK. False positives are NOT OK.
    """
    snap_cte, params = snapshot_cte(mode)
    # Reduce odds rows to distinct event-level rows.
    #
    # Paranoid filtering: home_norm/away_norm can be NULL in older snapshots (pipeline schema
    # allows it). We must never treat NULL as the literal string "None" because that would
    # collapse unrelated events together and create false positives.
    sql_events = f"""
    WITH {snap_cte}
    SELECT
      book,
      source_event_id,
      MIN(sport) AS sport,
      MIN(league) AS league,
      MIN(home_norm) AS home_norm,
      MIN(away_norm) AS away_norm,
      MIN(start_time_utc) AS start_time_utc
    FROM snap
    WHERE home_norm IS NOT NULL
      AND away_norm IS NOT NULL
      AND TRIM(home_norm) != ''
      AND TRIM(away_norm) != ''
      AND TRIM(home_norm) != TRIM(away_norm)
    GROUP BY book, source_event_id
    """
    rows = conn.execute(sql_events, tuple(params)).fetchall()
    events = [
        EventRow(
            book=str(r["book"]),
            source_event_id=str(r["source_event_id"]),
            sport=str(r["sport"]),
            league=(str(r["league"]) if r["league"] is not None and str(r["league"]).strip() else None),
            home_norm=str(r["home_norm"]),
            away_norm=str(r["away_norm"]),
            start_time_utc=str(r["start_time_utc"]),
        )
        for r in rows
    ]

    by_book = Counter(e.book for e in events)

    # Group by strict key (sport + normalized teams, direction preserved).
    grouped: dict[tuple[str, str, str], list[EventRow]] = defaultdict(list)
    for e in events:
        grouped[(e.sport, e.home_norm, e.away_norm)].append(e)

    now_iso = isoformat_z(utc_now())
    to_upsert: list[tuple[object, ...]] = []

    clusters_total = 0
    matched_clusters = 0
    unmatched_by_book = Counter()
    unmatched_teams = Counter()

    for (sport, home_norm, away_norm), group_events in grouped.items():
        clusters = _cluster_events(group_events, max_diff_minutes=10)
        clusters_total += len(clusters)
        for cluster in clusters:
            books_in_cluster = {e.book for e in cluster}
            if len(books_in_cluster) >= 2:
                matched_clusters += 1
            else:
                # This cluster cannot be linked cross-book in v1.
                only = next(iter(books_in_cluster))
                # Count individual events, not clusters, to keep the "matched vs unmatched"
                # report intuitive.
                unmatched_by_book[only] += len(cluster)
                unmatched_teams[home_norm] += 1
                unmatched_teams[away_norm] += 1

            # Deterministic canonical kickoff for the cluster:
            # - sort by time
            # - pick "median" (right-middle for even counts via n//2)
            # - round to 5 minutes
            cluster_sorted = sorted(cluster, key=lambda e: e.start_dt())
            median_dt = cluster_sorted[len(cluster_sorted) // 2].start_dt()
            kickoff_rounded = round_dt_to_nearest_5min(median_dt)
            kickoff_iso = isoformat_z(kickoff_rounded)
            gid = _global_event_id(
                sport=sport,
                home_norm=home_norm,
                away_norm=away_norm,
                kickoff_rounded_5min_iso=kickoff_iso,
            )

            for e in cluster:
                to_upsert.append(
                    (
                        gid,
                        e.book,
                        e.source_event_id,
                        e.sport,
                        e.league,
                        e.home_norm,
                        e.away_norm,
                        e.start_time_utc,
                        1.0,  # strict match confidence
                        now_iso,
                        now_iso,
                    )
                )

    # Upsert into event_map (idempotent for a given (book, source_event_id)) and
    # delete invalid snapshot events (NULL/empty home/away) to prevent false positives.
    conn.execute("BEGIN;")
    try:
        sql_delete_invalid = f"""
        WITH {snap_cte}
        DELETE FROM event_map
        WHERE EXISTS (
          SELECT 1
          FROM snap s
          WHERE s.book = event_map.book
            AND s.source_event_id = event_map.source_event_id
            AND (
              s.home_norm IS NULL OR s.away_norm IS NULL
              OR TRIM(s.home_norm) = '' OR TRIM(s.away_norm) = ''
              OR TRIM(s.home_norm) = TRIM(s.away_norm)
            )
        )
        """
        conn.execute(sql_delete_invalid, tuple(params))

        conn.executemany(
            """
            INSERT INTO event_map(
              global_event_id, book, source_event_id, sport, league,
              home_norm, away_norm, start_time_utc, confidence,
              created_at_utc, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(book, source_event_id) DO UPDATE SET
              global_event_id = excluded.global_event_id,
              sport = excluded.sport,
              league = excluded.league,
              home_norm = excluded.home_norm,
              away_norm = excluded.away_norm,
              start_time_utc = excluded.start_time_utc,
              confidence = excluded.confidence,
              updated_at_utc = excluded.updated_at_utc
            """,
            to_upsert,
        )
        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise

    top_unmatched = sorted(unmatched_teams.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
    return EventMapStats(
        snapshot_mode=mode.mode,
        input_events_total=len(events),
        input_events_by_book=dict(sorted(by_book.items())),
        clusters_total=clusters_total,
        matched_clusters=matched_clusters,
        unmatched_events_by_book=dict(sorted(unmatched_by_book.items())),
        top_unmatched_teams=top_unmatched,
    )

