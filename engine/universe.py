"""Shared demo universe for the live worker and API hub."""

from __future__ import annotations

from company.company import Company
from company.economy import Economy
from traders.fair_value_trader import FairValueTrader
from traders.market_maker import MarketMaker
from traders.mean_reversion_trader import MeanReversionTrader
from traders.momentum_trader import MomentumTrader
from traders.random_trader import RandomTrader


def build_demo_universe(seed: int = 42):
    """Return (companies, traders) for a small live desk."""
    economy = Economy(0.05)
    companies = {
        "ABC": Company(
            "ABC Incorporated",
            "Technology",
            10_000_000,
            2_000_000,
            1_000_000,
            3_600_000,
            8_000_000,
            1_000_000,
            0.5,
            symbol="ABC",
        ),
        "XYZ": Company(
            "XYZ Holdings",
            "Finance",
            8_000_000,
            1_500_000,
            800_000,
            2_800_000,
            6_000_000,
            900_000,
            0.4,
            symbol="XYZ",
        ),
    }
    for c in companies.values():
        c.apply_economy(economy)

    traders = []
    for sym in companies:
        for j in range(2):
            mm = MarketMaker(f"MM-{sym}-{j}", 300_000, 15_000, 0)
            mm.symbol = sym
            mm.average_wait = 1
            traders.append(mm)
        for j in range(4):
            r = RandomTrader(f"RND-{sym}-{j}", 25_000, 80, 0)
            r.symbol = sym
            r.activity_rate = 0.45
            traders.append(r)
        fv = FairValueTrader(f"FV-{sym}", 40_000, 200, 0)
        fv.symbol = sym
        traders.append(fv)
        mt = MomentumTrader(f"MOM-{sym}", 40_000, 150, 0)
        mt.symbol = sym
        traders.append(mt)
        mr = MeanReversionTrader(f"MR-{sym}", 30_000, 100, 0)
        mr.symbol = sym
        traders.append(mr)

    return companies, traders
