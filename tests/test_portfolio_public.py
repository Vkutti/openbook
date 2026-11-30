"""Phase 3: public desk portfolio aggregates."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from api.app import app
from company.company import Company
from exchange.exchange import Exchange
from simulation.lifecycle import mark_price
from simulation.portfolio_public import (
    build_live_portfolio_payload,
    desk_aggregate,
    desk_from_day_summary,
)
from simulation.simulation import Simulation
from traders.market_maker import MarketMaker
from traders.random_trader import RandomTrader


client = TestClient(app)


def _sim():
    co = Company("ABC Inc", "Technology", 1e7, 2e6, 1e6, 3.6e6, 8e6, 1e6, 0.5, symbol="ABC")
    mm = MarketMaker("mm", 100_000, 1_000, 0)
    mm.symbol = "ABC"
    rnd = RandomTrader("rnd", 5_000, 20, 0)
    rnd.symbol = "ABC"
    return Simulation(
        Exchange(),
        [mm, rnd],
        company=co,
        days=1,
        enable_auctions=False,
        live_mode=True,
    )


def test_desk_aggregate_public_shape_no_leaks():
    sim = _sim()
    sim._mark_day_open()
    desk = desk_aggregate(sim)
    assert desk["equity"]["mtm"] > 0
    assert desk["equity"]["cash"] > 0
    assert any(h["symbol"] == "ABC" for h in desk["holdings_by_symbol"])
    assert desk["by_strategy"]
    for row in desk["by_strategy"]:
        assert "trader_id" not in row
        assert "name" not in row
        assert "type" in row
    blob = json.dumps(desk)
    for banned in ("fundamental_value", "fundamental_price", "magnitude", "trader_id"):
        assert banned not in blob


def test_desk_from_day_summary_sums_strategy_equity():
    summary = {
        "day": 0,
        "tick": 390,
        "strategies": [
            {
                "type": "MarketMaker",
                "n_agents": 2,
                "open_equity": 100.0,
                "close_equity": 110.0,
                "pnl": 10.0,
                "return_pct": 10.0,
            },
            {
                "type": "RandomTrader",
                "n_agents": 1,
                "open_equity": 50.0,
                "close_equity": 40.0,
                "pnl": -10.0,
                "return_pct": -20.0,
            },
        ],
        "symbols": {"ABC": {"close": 12.5}},
        "lifecycle": {"policy": "recapitalize", "actions": 0, "by_type": {}},
    }
    desk = desk_from_day_summary(summary)
    assert desk["equity"]["mtm"] == 150.0
    assert desk["equity"]["day_pnl"] == 0.0
    assert len(desk["by_strategy"]) == 2


def test_build_payload_from_simulation():
    sim = _sim()
    sim._mark_day_open()
    # Ensure marks exist without needing FV in payload
    _ = mark_price(sim, "ABC")
    payload = build_live_portfolio_payload(simulation=sim, runs_dir=None)
    assert payload["ok"] is True
    assert payload["seed"] is None
    assert payload["source"] == "worker"
    assert payload["equity"]["mtm"] is not None
    blob = json.dumps(payload).lower()
    for banned in ("fundamental_value", "fundamental_price", "magnitude", "trader_id"):
        assert banned not in blob


def test_live_portfolio_endpoint_contract():
    res = client.get("/live/portfolio")
    assert res.status_code == 200
    body = res.json()
    assert body.get("ok") is True
    assert body.get("seed") is None
    assert "equity" in body
    assert "holdings_by_symbol" in body
    assert "by_strategy" in body
    assert "equity_curve" in body
    assert "sector_breakdown" in body
    blob = res.text.lower()
    for banned in ("fundamental_value", "fundamental_price", "magnitude", "trader_id", "fv_bias"):
        assert banned not in blob
