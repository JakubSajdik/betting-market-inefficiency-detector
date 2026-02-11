from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def isoformat_z(dt: datetime) -> str:
    """
    UTC ISO-8601 with Z suffix, seconds precision.
    """
    if dt.tzinfo is None:
        raise ValueError("datetime must be tz-aware")
    dt_utc = dt.astimezone(timezone.utc)
    return dt_utc.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_datetime_utc(s: str) -> datetime:
    """
    Parses ISO-8601 timestamps produced by the pipeline (e.g. "...Z").
    """
    s = str(s)
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        # Treat naive timestamps as UTC (paranoid but practical for SQLite text fields).
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def round_dt_to_nearest_5min(dt: datetime) -> datetime:
    """
    Deterministically floor to 5-minute bucket.

    Note: The name is kept for backwards compatibility within this package, but the
    behavior is intentionally "always round down" to avoid cross-snapshot drift.
    """
    if dt.tzinfo is None:
        raise ValueError("datetime must be tz-aware")
    dt = dt.astimezone(timezone.utc).replace(second=0, microsecond=0)

    # Work in epoch seconds to handle hour/day rollover correctly.
    ts = int(dt.timestamp())
    floored = ts - (ts % 300)  # 300s = 5 minutes
    return datetime.fromtimestamp(floored, tz=timezone.utc)


def sha1_hex(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8", errors="replace")).hexdigest()


def json_dumps_canonical(obj: object) -> str:
    """
    Deterministic, ASCII-safe JSON.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


@dataclass(frozen=True)
class SnapshotMode:
    """
    Snapshot selection for debugging staleness.
    """

    mode: str  # "latest_per_book" | "since_minutes"
    since_minutes: int | None = None

    @classmethod
    def latest_per_book(cls) -> "SnapshotMode":
        return cls(mode="latest_per_book", since_minutes=None)

    @classmethod
    def since_minutes(cls, minutes: int) -> "SnapshotMode":
        if minutes <= 0:
            raise ValueError("since_minutes must be > 0")
        return cls(mode="since_minutes", since_minutes=int(minutes))

    def threshold_utc_iso(self, *, now: datetime | None = None) -> str:
        if self.mode != "since_minutes":
            raise ValueError("threshold only applies to since_minutes mode")
        n = utc_now() if now is None else now
        return isoformat_z(n - timedelta(minutes=int(self.since_minutes or 0)))

