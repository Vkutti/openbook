"""Phase 6: equity tracking, daily summaries, broke-agent policy."""

from __future__ import annotations

import io
from contextlib import redirect_stdout

from company.economy import Economy
from exchange.exchange import Exchange
from main import build_companies, build_traders, seed_everything
from simulation.clock import MINUTES_PER_DAY
from simulation.lifecycle import BrokeAgentPolicy, trader_equity
from simulation.simulation import Simulation
from traders.random_trader import RandomTrader


def _build(seed=42, days=1, n_traders=50, live_mode=False, enable_broke_policy=None):
    seed_everything(seed)
    companies = build_companies()
    traders = build_traders(list(companies.keys()))[:n_traders]
    return Simulation(
        Exchange(),
        traders,
        companies=companies,
        days=days,
        economy=Economy(0.05),
        enable_session_prints=True,
        enable_circuit_breakers=True,
        seed=seed,
        live_mode=live_mode,
        enable_broke_policy=enable_broke_policy,
    )


def test_daily_summary_has_ohlc_and_strategy_pnl_no_agent_names():
    sim = _build(seed=42, days=1, n_traders=60)
    with redirect_stdout(io.StringIO()):
        sim.run()
    assert len(sim.daily_summaries) >= 1
    summary = sim.daily_summaries[0]
    assert "symbols" in summary
    assert "ABC" in summary["symbols"]
    abc = summary["symbols"]["ABC"]
    for key in ("open", "high", "low", "close", "volume", "vwap"):
        assert key in abc
    assert abc["high"] >= abc["low"]
    assert "strategies" in summary
    assert summary["strategies"]
    blob = str(summary)
    # Public summary must not include agent display names from FIRST_NAMES pool tags oddly —
    # ensure no trader_id / name fields on strategy rows
    for row in summary["strategies"]:
        assert "name" not in row
        assert "trader_id" not in row
        assert "type" in row
        assert "pnl" in row
    assert "lifecycle" in summary
    assert summary["lifecycle"]["policy"] == "recapitalize"


def test_multi_day_sharpe_field_present():
    sim = _build(seed=3, days=3, n_traders=40)
    with redirect_stdout(io.StringIO()):
        sim.run()
    assert len(sim.daily_summaries) == 3
    assert [s["day"] for s in sim.daily_summaries] == [0, 1, 2]
    last = sim.daily_summaries[-1]
    assert "sharpe_by_strategy" in last
    assert isinstance(last["sharpe_by_strategy"], dict)


def test_broke_policy_recapitalizes_insolvent_agent():
    sim = _build(seed=1, days=1, n_traders=20, live_mode=True, enable_broke_policy=True)
    # Force one agent broke before EOD
    victim = sim.traders[0]
    victim.money = 0.0
    victim.shares = 0
    prices = {sym: 10.0 for sym in sim.companies}
    assert sim.broke_policy.is_broke(victim, prices)

    actions = sim.broke_policy.apply(sim, prices)
    assert actions
    assert actions[0]["action"] == "recapitalize"
    assert "name" not in actions[0]
    assert victim.money > 0
    assert victim.shares > 0


def test_broke_policy_off_preserves_batch_cash_path():
    """Batch default: broke policy disabled so seed pins stay stable."""
    sim = _build(seed=42, days=1, n_traders=40, live_mode=False)
    assert sim.enable_broke_policy is False
    with redirect_stdout(io.StringIO()):
        sim.run()
    # Summary still produced
    assert sim.daily_summaries
    assert sim.daily_summaries[0]["lifecycle"]["actions"] == 0


def test_equity_tracker_agent_rows_internal_only():
    sim = _build(seed=5, days=1, n_traders=30)
    with redirect_stdout(io.StringIO()):
        sim.start().advance_to(MINUTES_PER_DAY).finish()
    assert sim.equity_tracker.days_closed >= 1
    internal = sim.equity_tracker.agent_day_pnl[-1]
    assert "agents" in internal
    assert internal["agents"][0]["name"]  # internal may have names
    # Public summary does not
    pub = sim.daily_summaries[-1]
    assert all("name" not in s for s in pub["strategies"])


def test_replace_mode_swaps_trader_id():
    policy = BrokeAgentPolicy(mode="replace", min_equity=1e9)  # everyone "broke"
    seed_everything(2)
    companies = build_companies()
    t = RandomTrader("X-RND0", 10, 0, 0)
    t.symbol = "ABC"
    sim = Simulation(
        Exchange(),
        [t],
        companies={"ABC": companies["ABC"]},
        days=1,
        economy=Economy(0.05),
        enable_broke_policy=True,
        broke_policy_mode="replace",
    )
    sim.broke_policy = policy
    old_id = t.trader_id
    actions = policy.apply(sim, {"ABC": 10.0})
    assert actions[0]["action"] == "replace"
    assert sim.traders[0].trader_id != old_id
    assert old_id not in sim.trader_map
