from __future__ import annotations

from arb.arbitrage import detect_opportunities
from arb.best_odds import BestOddsRow


def test_1x2_arb_math_correctness():
    # 1/2.2 + 1/3.6 + 1/4.2 = ~0.970418 => arb ~2.9582%
    best = [
        BestOddsRow("G", "1X2", "HOME", 2.2, "fortuna", None, None),
        BestOddsRow("G", "1X2", "DRAW", 3.6, "chance", None, None),
        BestOddsRow("G", "1X2", "AWAY", 4.2, "synot", None, None),
    ]
    opps = detect_opportunities(best, total_stake=100.0)
    assert len(opps) == 1
    o = opps[0]
    assert o.market == "1X2"
    assert abs(o.arb_percentage - 2.9582) < 1e-3
    assert abs(sum(o.stakes.values()) - 100.0) < 1e-6


def test_no_arb_when_sum_ge_1():
    best = [
        BestOddsRow("G", "1X2", "HOME", 2.0, "fortuna", None, None),
        BestOddsRow("G", "1X2", "DRAW", 3.0, "chance", None, None),
        BestOddsRow("G", "1X2", "AWAY", 3.0, "synot", None, None),
    ]
    opps = detect_opportunities(best, total_stake=100.0)
    assert opps == []

