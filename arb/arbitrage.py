from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .best_odds import CANONICAL_MARKETS, BestOddsRow


@dataclass(frozen=True)
class Opportunity:
    global_event_id: str
    market: str
    arb_percentage: float
    books_used: dict[str, str]  # selection -> book
    odds_used: dict[str, float]  # selection -> decimal odds
    stakes: dict[str, float]  # selection -> stake amount


def _inv_sum(odds: Iterable[float]) -> float:
    s = 0.0
    for o in odds:
        if o <= 1.0:
            # Pipeline validates odds_decimal > 1.0; treat <=1 as invalid here too.
            return float("inf")
        s += 1.0 / float(o)
    return s


def _stake_split(*, total_stake: float, odds_by_selection: dict[str, float]) -> dict[str, float]:
    invs = {sel: 1.0 / float(odds) for sel, odds in odds_by_selection.items()}
    s = sum(invs.values())
    if s <= 0:
        return {sel: 0.0 for sel in odds_by_selection}
    # Keep raw floats; consumer can round for display.
    return {sel: float(total_stake) * inv / s for sel, inv in invs.items()}


def detect_opportunities(
    best_rows: list[BestOddsRow],
    *,
    total_stake: float = 100.0,
    eps: float = 1e-12,
) -> list[Opportunity]:
    """
    Compute arbitrage opportunities using best odds per selection.
    """
    # Index: (global_event_id, market) -> selection -> row
    idx: dict[tuple[str, str], dict[str, BestOddsRow]] = {}
    for r in best_rows:
        idx.setdefault((r.global_event_id, r.market), {})[r.selection] = r

    out: list[Opportunity] = []
    for (gid, market), by_sel in sorted(idx.items()):
        if market not in CANONICAL_MARKETS:
            continue
        required = CANONICAL_MARKETS[market]
        if any(sel not in by_sel for sel in required):
            continue

        odds_used = {sel: float(by_sel[sel].best_odds_decimal) for sel in required}
        inv_sum = _inv_sum(odds_used.values())
        if inv_sum < 1.0 - float(eps):
            arb_pct = (1.0 - inv_sum) * 100.0
            books_used = {sel: str(by_sel[sel].best_book) for sel in required}
            stakes = _stake_split(total_stake=float(total_stake), odds_by_selection=odds_used)
            out.append(
                Opportunity(
                    global_event_id=gid,
                    market=market,
                    arb_percentage=float(arb_pct),
                    books_used=books_used,
                    odds_used=odds_used,
                    stakes=stakes,
                )
            )

    out.sort(key=lambda o: o.arb_percentage, reverse=True)
    return out

