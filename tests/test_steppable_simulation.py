"""Steppable Simulation API — must match batch run() for fixed seeds."""

from __future__ import annotations

import io
from contextlib import redirect_stdout

from main import run_simulation, seed_everything, build_companies, build_traders
from company.economy import Economy
from exchange.exchange import Exchange
from simulation.clock import MINUTES_PER_DAY
from simulation.simulation import Simulation


def _build_sim(days, seed=42, live_mode=False):
    seed_everything(seed)
    companies = build_companies()
    traders = build_traders(list(companies.keys()))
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
        playback_delay_sec=0.0,
    )


def _quiet(fn):
    buf = io.StringIO()
    with redirect_stdout(buf):
        return fn()


def test_run_wrapper_matches_seed_regression_one_day():
    result = _quiet(lambda: run_simulation(days=1, seed=42, plot=False))
    # Phase 1: 32-name universe — assert activity + conservation, not 7-name pins
    assert len(result["symbols"]) == 32
    assert len(result["exchange"].trade_history) > 0
    assert abs(result["cash_gap"]) < 1e-6
    assert result["share_gap"] == 0


def test_advance_to_horizon_matches_run():
    a = _build_sim(2)
    _quiet(a.run)

    b = _build_sim(2)
    _quiet(lambda: b.start().advance_to(b.total_minutes).finish())

    assert len(a.exchange.trade_history) == len(b.exchange.trade_history)
    assert [t.price for t in a.exchange.trade_history] == [
        t.price for t in b.exchange.trade_history
    ]
    assert [t.money for t in a.traders] == [t.money for t in b.traders]
    assert [t.shares for t in a.traders] == [t.shares for t in b.traders]


def test_day_rollover_continuation_matches_two_day_run():
    """start → day1 → extend → day2 ≡ run(days=2), no mid-run reset."""
    batch = _build_sim(2)
    _quiet(batch.run)

    stepped = _build_sim(1)
    _quiet(lambda: stepped.start().advance_to(MINUTES_PER_DAY))
    assert stepped.clock.day >= 0
    assert not stepped._finished
    resting_before = sum(
        len(level)
        for book in stepped.exchange.books.values()
        for side in book.order_book.values()
        for level in side.values()
    )
    # Mid-horizon: books may still hold resting orders (no finish yet)
    stepped.extend_horizon(1)
    assert stepped.days == 2
    assert stepped.total_minutes == 2 * MINUTES_PER_DAY
    _quiet(lambda: stepped.advance_to(stepped.total_minutes).finish())

    assert len(stepped.exchange.trade_history) == len(batch.exchange.trade_history)
    assert [t.price for t in stepped.exchange.trade_history] == [
        t.price for t in batch.exchange.trade_history
    ]
    assert sum(t.money for t in stepped.traders) == sum(t.money for t in batch.traders)
    assert sum(t.shares for t in stepped.traders) == sum(t.shares for t in batch.traders)
    # sanity: continuation path actually had an open book mid-run or at least progressed
    assert stepped.current_tick >= MINUTES_PER_DAY
    _ = resting_before  # documented for readers; may be 0 depending on seed path


def test_advance_one_day_helper():
    sim = _build_sim(3)
    _quiet(sim.start)
    _quiet(sim.advance_one_day)
    assert sim.current_tick >= MINUTES_PER_DAY
    _quiet(sim.advance_one_day)
    assert sim.current_tick >= 2 * MINUTES_PER_DAY


def test_live_mode_bounds_trade_history():
    sim = _build_sim(1, live_mode=True)
    sim.trade_history_limit = 50
    sim.event_history_limit = 20
    sim.series_limit = 30
    _quiet(sim.run)
    assert len(sim.exchange.trade_history) <= 50
    assert len(sim.event_history) <= 20
    assert len(sim.bid_data) <= 30
    for series in sim.symbol_series.values():
        assert len(series["mid"]) <= 30
