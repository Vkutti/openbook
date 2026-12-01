"""Paper DB failures must not stall second-by-second live publishes."""

from datetime import datetime
from unittest.mock import patch

from company.economy import Economy
from exchange.exchange import Exchange
from engine.live_runner import LiveRunner
from main import build_companies, build_traders, seed_everything
from simulation.clock import ManualClock
from simulation.session import EXCHANGE_TZ
from simulation.simulation import Simulation


def test_paper_drain_failure_backs_off_and_still_flushes(tmp_path):
    seed_everything(5)
    companies = build_companies()
    symbols = list(companies.keys())[:3]
    companies = {s: companies[s] for s in symbols}
    sim = Simulation(
        Exchange(),
        build_traders(symbols)[:30],
        companies=companies,
        days=1,
        economy=Economy(0.05),
        seed=5,
        live_mode=True,
    )
    clock = ManualClock(datetime(2024, 6, 3, 12, 0, tzinfo=EXCHANGE_TZ))
    runner = LiveRunner(
        sim,
        clock=clock,
        session_mode="always_open",
        time_scale=60.0,
        runs_dir=tmp_path,
        auto_restore=False,
    )
    runner.paper_fail_backoff_sec = 30.0

    with patch(
        "simulation.paper_bridge.drain_inbound_orders",
        side_effect=RuntimeError("pool timeout"),
    ):
        runner.poll()

    assert runner._paper_backoff_until > 0
    assert runner.recorder is not None
    assert any(tmp_path.rglob("meta.json"))
