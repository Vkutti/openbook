"""Pinned fixed-seed baselines for live-pivot refactors.

These pins must stay green while Simulation becomes steppable / calendar-aware.
Seeded offline runs only — live mode remains unseeded by design.
"""

from __future__ import annotations

import io
from contextlib import redirect_stdout

import pytest

from main import run_simulation

# Captured on 2026-11-28 against current main.run_simulation(seed=42, plot=False).
GOLDEN = {
    1: {
        "trade_count": 1829,
        "last_prices": {
            "ABC": 23.86,
            "NBK": 16.45,
            "HLX": 15.39,
            "VLT": 9.84,
            "ORB": 11.07,
            "FRG": 12.62,
            "NVA": 10.64,
        },
        "final_cash": 11358494.31618,
        "final_shares": 323579,
        "total_fees": 505.68382,
    },
    5: {
        "trade_count": 9195,
        "last_prices": {
            "ABC": 23.37,
            "NBK": 16.5,
            "HLX": 15.81,
            "VLT": 10.07,
            "ORB": 10.96,
            "FRG": 12.7,
            "NVA": 10.85,
        },
        "final_cash": 11356802.51404,
        "final_shares": 323579,
        "total_fees": 2197.48596,
    },
}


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
    }


@pytest.mark.parametrize("days", [1, 5])
def test_seed_42_regression_pins(days):
    expected = GOLDEN[days]
    fp = _fingerprint(_quiet_run(days))

    assert fp["trade_count"] == expected["trade_count"]
    assert fp["final_shares"] == expected["final_shares"]
    assert fp["share_gap"] == 0
    assert abs(fp["cash_gap"]) < 1e-6
    assert abs(fp["final_cash"] - expected["final_cash"]) < 1e-4
    assert abs(fp["total_fees"] - expected["total_fees"]) < 1e-4
    for sym, px in expected["last_prices"].items():
        assert fp["last_prices"][sym] == pytest.approx(px, abs=1e-6)


def test_seed_42_one_day_is_deterministic_across_two_runs():
    a = _fingerprint(_quiet_run(1))
    b = _fingerprint(_quiet_run(1))
    assert a == b
