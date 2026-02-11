from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Iterable


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        # Assume UTC if tz-naive (last resort).
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_datetime_utc(value: Any) -> datetime:
    """
    Parse datetime-like inputs and return tz-aware UTC datetime.

    Supported:
    - datetime (naive treated as UTC)
    - ISO-8601 strings, including trailing "Z"
    """
    if isinstance(value, datetime):
        return to_utc(value).replace(microsecond=0)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            raise ValueError("empty datetime string")
        # Python doesn't parse "Z" in fromisoformat() until 3.11; normalize.
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(s)
            return to_utc(dt).replace(microsecond=0)
        except ValueError:
            # Optional dependency fallback (some scrapers already include it).
            try:
                from dateutil.parser import isoparse  # type: ignore
            except Exception as exc:  # noqa: BLE001
                raise ValueError(f"unsupported datetime format: {value!r}") from exc
            dt2 = isoparse(value)
            return to_utc(dt2).replace(microsecond=0)
    raise ValueError(f"unsupported datetime type: {type(value).__name__}")


def isoformat_z(dt: datetime) -> str:
    return to_utc(dt).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def stable_json_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str)


def sha1_hex(text: str) -> str:
    # usedforsecurity=False is not available on all Python builds; keep simple.
    return hashlib.sha1(text.encode("utf-8", errors="replace")).hexdigest()


def raw_hash_for_segment(segment: Any) -> str:
    return sha1_hex(stable_json_dumps(segment))


_VS_SPLIT_RE = re.compile(r"\s+(?:vs\.?|v\.?|-\s*|\u2013|\u2014)\s+", re.IGNORECASE)


def split_home_away(event_name: str | None) -> tuple[str | None, str | None]:
    """
    Best-effort split for strings like:
    - "Team A vs Team B"
    - "Team A - Team B"
    """
    if not event_name:
        return None, None
    parts = [p.strip() for p in _VS_SPLIT_RE.split(event_name.strip()) if p.strip()]
    if len(parts) >= 2:
        return parts[0], parts[1]
    return None, None


def coerce_float_decimal(value: Any) -> float:
    """
    Coerce bookmaker odds into a float (decimal odds).
    Accepts:
    - int/float
    - strings like "1.90" or "1,90"
    """
    if isinstance(value, (int, float)):
        f = float(value)
    elif isinstance(value, str):
        s = value.strip().replace(",", ".")
        f = float(s)
    else:
        raise ValueError(f"unsupported odds type: {type(value).__name__}")
    if not math.isfinite(f):
        raise ValueError("odds is not finite")
    return f


def normalize_1x2_market_name(name: str | None) -> str | None:
    if not name:
        return None
    n = name.strip().lower()
    # 1X2 "full time result" market (common aliases across the three books).
    if n in {"1x2", "match", "zapas", "zápas", "full time result", "result"}:
        return "1X2"
    # Double chance.
    if "dvojtip" in n or "double chance" in n:
        return "DC"

    return name.strip()


def normalize_selection(selection: str | None) -> str | None:
    if not selection:
        return None
    s = selection.strip()
    key = s.upper()
    mapping = {
        "1": "HOME",
        "HOME": "HOME",
        "DOMACI": "HOME",
        "DOMÁCI": "HOME",
        "X": "DRAW",
        "0": "DRAW",  # synottip uses "0" for draw sometimes
        "DRAW": "DRAW",
        "REMIZA": "DRAW",
        "REMÍZA": "DRAW",
        "2": "AWAY",
        "AWAY": "AWAY",
        "HOSTIA": "AWAY",
        # Double chance (Fortuna: "dvojtip"; selections commonly "1X", "X2", "12").
        "1X": "HOME_OR_DRAW",
        "X1": "HOME_OR_DRAW",
        "X2": "DRAW_OR_AWAY",
        "2X": "DRAW_OR_AWAY",
        "12": "HOME_OR_AWAY",
    }
    if key in mapping:
        return mapping[key]

    # Over/Under
    if key.startswith("OVER"):
        return "OVER"
    if key.startswith("UNDER"):
        return "UNDER"

    # BTTS (both teams to score)
    if key in {"YES", "ANO"}:
        return "YES"
    if key in {"NO", "NIE"}:
        return "NO"

    return s


def first_non_empty(values: Iterable[str | None]) -> str | None:
    for v in values:
        if v is not None and str(v).strip():
            return str(v).strip()
    return None


def strip_accents(s: str) -> str:
    # Convert to closest ASCII by dropping combining marks.
    # Example: "Vitória" -> "Vitoria"
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


_TEAM_STOPWORDS_RE = re.compile(r"\b(?:fc|fk|cf|afc|ac|sc|svk|tj|sk|as)\b", re.IGNORECASE)
_TEAM_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+", re.IGNORECASE)


def normalize_team_name(name: str) -> str:
    """
    Simple team normalization to support later cross-book matching:
    - lowercase
    - strip accents
    - remove common club prefixes/suffixes (FC/FK/CF/...)
    - collapse whitespace/punctuation
    """
    s = strip_accents(name or "").lower()
    s = _TEAM_STOPWORDS_RE.sub(" ", s)
    s = _TEAM_NON_ALNUM_RE.sub(" ", s)
    s = " ".join(part for part in s.split() if part)
    return s


def assert_home_away_not_swapped(*, event_name: str | None, home_raw: str, away_raw: str) -> None:
    """
    Paranoid sanity check: if we have an event name like "A - B" and separate
    home/away fields, fail fast when they appear swapped.
    """

    h2, a2 = split_home_away(event_name)
    if not h2 or not a2:
        return
    h_expected = normalize_team_name(h2)
    a_expected = normalize_team_name(a2)
    h_got = normalize_team_name(home_raw)
    a_got = normalize_team_name(away_raw)

    # If event_name suggests the opposite order, it is safer to fail than to
    # store corrupted home/away (which breaks downstream matching).
    if h_got and a_got and h_got == a_expected and a_got == h_expected:
        raise ValueError(f"home/away appear swapped vs event_name={event_name!r}")

