"""Pinned fixed-seed baselines for live-pivot refactors.

Phase 1 expanded the universe to 32 profile-backed listings and scaled
traders, so absolute trade/price pins from the 7-name era are retired.
We still require: conservation, determinism, and ABC continuity.
"""

from __future__ import annotations

import io
from contextlib import redirect_stdout

from main import run_simulation


def _quiet_run(days: int, seed: int = 42):
    buf = io.StringIO()
    with redirect_stdout(buf):
        return run_simulation(days=days, seed=seed, plot=False, verbose=False)


def _fingerprint(result):
    exchange = result["exchange"]
    traders = result["traders"]
    sim = result["simulation"]
    last_prices = {}
    for sym in result["symbols"]:
        px = exchange.get_last_trade_price(sym)
        last_prices[sym] = None if px is None else round(float(px), 6)
    return {
        "trade_count": len(exchange.trade_history),
        "last_prices": last_prices,
        "final_cash": round(sum(t.money for t in traders), 5),
        "final_shares": sum(t.shares for t in traders),
        "total_fees": round(sim.total_fees, 5),
        "cash_gap": result["cash_gap"],
        "share_gap": result["share_gap"],
        "symbols": sorted(result["symbols"]),
    }


def test_seed_42_one_day_conservation_and_universe():
    fp = _fingerprint(_quiet_run(1))
    assert len(fp["symbols"]) == 32
    assert "ABC" in fp["symbols"]
    assert "CRU" in fp["symbols"]  # Energy
    assert fp["share_gap"] == 0
    assert abs(fp["cash_gap"]) < 1e-6
    assert fp["trade_count"] > 0
    assert fp["last_prices"]["ABC"] is not None


def test_seed_42_one_day_is_deterministic_across_two_runs():
    a = _fingerprint(_quiet_run(1))
    b = _fingerprint(_quiet_run(1))
    assert a == b
