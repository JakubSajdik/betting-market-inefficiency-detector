from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

from .utils import coerce_float_decimal, isoformat_z, normalize_team_name, parse_datetime_utc, to_utc


BookId = Literal["fortuna", "chance", "synot"]


@dataclass(frozen=True)
class NormalizedOdds:
    # Canonical schema (minimum required by user).
    book: BookId
    sport: str
    league: str | None
    source_event_id: str
    source_market_id: str | None
    event_name_raw: str | None
    home_raw: str
    away_raw: str
    home_norm: str
    away_norm: str
    start_time_utc: datetime
    market: str
    selection: str
    odds_decimal: float
    fetched_at_utc: datetime
    raw_hash: str

    def validate(self) -> "NormalizedOdds":
        # Strings
        if not self.sport.strip():
            raise ValueError("sport is required")
        if not self.source_event_id.strip():
            raise ValueError("source_event_id is required")
        if not self.home_raw.strip():
            raise ValueError("home_raw is required")
        if not self.away_raw.strip():
            raise ValueError("away_raw is required")
        if not self.home_norm.strip():
            raise ValueError("home_norm is required")
        if not self.away_norm.strip():
            raise ValueError("away_norm is required")
        if self.home_norm.strip() == self.away_norm.strip():
            raise ValueError("home_norm and away_norm must differ")
        if not self.market.strip():
            raise ValueError("market is required")
        if not self.selection.strip():
            raise ValueError("selection is required")
        if not self.raw_hash.strip():
            raise ValueError("raw_hash is required")

        # Datetimes must be UTC
        st = self.start_time_utc
        fa = self.fetched_at_utc
        if st.tzinfo is None:
            raise ValueError("start_time_utc must be tz-aware")
        if fa.tzinfo is None:
            raise ValueError("fetched_at_utc must be tz-aware")
        if to_utc(st).tzinfo != timezone.utc:
            raise ValueError("start_time_utc must be in UTC")
        if to_utc(fa).tzinfo != timezone.utc:
            raise ValueError("fetched_at_utc must be in UTC")

        # Odds
        odds = coerce_float_decimal(self.odds_decimal)
        # Decimal odds must be strictly greater than 1.0 (1.0 would be a free bet / invalid).
        if odds <= 1.0:
            raise ValueError(f"odds_decimal must be > 1.0 (got {odds})")
        return self

    def as_sql_params(self) -> dict[str, Any]:
        return {
            "book": self.book,
            "fetched_at": isoformat_z(self.fetched_at_utc),
            "source_event_id": self.source_event_id,
            "source_market_id": self.source_market_id,
            "sport": self.sport,
            "league": self.league,
            "home_raw": self.home_raw,
            "away_raw": self.away_raw,
            "home_norm": self.home_norm,
            "away_norm": self.away_norm,
            "start_time_utc": isoformat_z(self.start_time_utc),
            "market": self.market,
            "selection": self.selection,
            "odds_decimal": float(self.odds_decimal),
            "raw_hash": self.raw_hash,
        }

    def as_csv_row(self) -> dict[str, Any]:
        # CSV-friendly row.
        return {
            **self.as_sql_params(),
            "event_name_raw": self.event_name_raw,
        }

    @classmethod
    def build(
        cls,
        *,
        book: BookId,
        sport: str,
        league: str | None,
        source_event_id: str,
        source_market_id: str | None,
        event_name_raw: str | None,
        home_raw: str,
        away_raw: str,
        home_norm: str | None = None,
        away_norm: str | None = None,
        start_time_utc: Any,
        market: str,
        selection: str,
        odds_decimal: Any,
        fetched_at_utc: Any,
        raw_hash: str,
    ) -> "NormalizedOdds":
        st = parse_datetime_utc(start_time_utc)
        fa = parse_datetime_utc(fetched_at_utc)
        odds = coerce_float_decimal(odds_decimal)
        obj = cls(
            book=book,
            sport=str(sport),
            league=(str(league) if league is not None and str(league).strip() else None),
            source_event_id=str(source_event_id),
            source_market_id=(str(source_market_id) if source_market_id is not None and str(source_market_id).strip() else None),
            event_name_raw=(str(event_name_raw) if event_name_raw is not None and str(event_name_raw).strip() else None),
            home_raw=str(home_raw),
            away_raw=str(away_raw),
            home_norm=str(home_norm) if home_norm is not None and str(home_norm).strip() else normalize_team_name(str(home_raw)),
            away_norm=str(away_norm) if away_norm is not None and str(away_norm).strip() else normalize_team_name(str(away_raw)),
            start_time_utc=st,
            market=str(market),
            selection=str(selection),
            odds_decimal=odds,
            fetched_at_utc=fa,
            raw_hash=str(raw_hash),
        )
        return obj.validate()

