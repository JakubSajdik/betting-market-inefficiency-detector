from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MarketSpec:
    market: str
    outcomes: list[str]
    aliases: list[str]


MARKETS: dict[str, MarketSpec] = {
    "1X2": MarketSpec(
        market="1X2",
        outcomes=["HOME", "DRAW", "AWAY"],
        aliases=[
            "1X2",
            # historical/non-normalized variants seen in some older runs
            "Vysledok zapasu",
            "Výsledok zápasu",
            "V\u00fdsledok z\u00e1pasu",
        ],
    ),
    "OU_2.5": MarketSpec(
        market="OU_2.5",
        outcomes=["+ 2.5", "- 2.5"],
        aliases=["OU_2.5", "O/U 2.5", "Over/Under 2.5"],
    ),
}


def compute_implied_sum(best_odds_by_outcome: dict[str, float]) -> float | None:
    if not best_odds_by_outcome:
        return None
    if any(v is None or v <= 1e-9 for v in best_odds_by_outcome.values()):
        return None
    return float(sum(1.0 / float(v) for v in best_odds_by_outcome.values()))


def distance_to_arb(implied_sum: float | None) -> tuple[float | None, bool]:
    if implied_sum is None:
        return None, False
    # Arbitrage exists if implied_sum < 1. We clamp to 0 for "distance".
    is_arb = implied_sum <= 1.0
    return float(max(0.0, implied_sum - 1.0)), is_arb

