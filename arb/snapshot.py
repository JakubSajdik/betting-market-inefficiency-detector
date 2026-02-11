from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .util import SnapshotMode


@dataclass(frozen=True)
class SnapshotQuery:
    sql_where: str
    params: tuple[object, ...]


def snapshot_where(mode: SnapshotMode) -> SnapshotQuery:
    """
    Returns a WHERE clause and parameters to restrict odds_snapshot rows.

    IMPORTANT: The pipeline stores timestamps as UTC ISO-8601 text, so lexicographic
    comparison is safe.
    """
    if mode.mode == "latest_per_book":
        # "Latest per book" requires a join, not a simple WHERE. We return a marker.
        return SnapshotQuery(sql_where="__LATEST_PER_BOOK__", params=())

    if mode.mode == "since_minutes":
        return SnapshotQuery(sql_where="fetched_at >= ?", params=(mode.threshold_utc_iso(),))

    raise ValueError(f"unknown snapshot mode: {mode}")


def snapshot_cte(mode: SnapshotMode, *, table_alias: str = "os") -> tuple[str, Sequence[object]]:
    """
    Returns a SQL fragment defining `snap` CTE with filtered odds_snapshot rows.
    """
    q = snapshot_where(mode)
    if q.sql_where == "__LATEST_PER_BOOK__":
        sql = f"""
        snap AS (
          SELECT {table_alias}.*
          FROM odds_snapshot {table_alias}
          JOIN (
            SELECT book, MAX(fetched_at) AS fetched_at
            FROM odds_snapshot
            GROUP BY book
          ) latest
          ON {table_alias}.book = latest.book AND {table_alias}.fetched_at = latest.fetched_at
        )
        """
        return sql, ()

    sql = f"""
    snap AS (
      SELECT {table_alias}.*
      FROM odds_snapshot {table_alias}
      WHERE {q.sql_where}
    )
    """
    return sql, q.params

