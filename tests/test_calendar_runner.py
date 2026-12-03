from datetime import date, datetime, timedelta

import pytest

from engine.live_runner import LiveRunner
from main import seed_everything, build_companies, build_traders
from company.economy import Economy
from exchange.exchange import Exchange
from simulation.calendar import (
    close_label_for_session_minute,
    is_trading_day,
    next_open,
    phase_from_calendar,
    session_bounds,
    wall_to_session_minute,
)
from simulation.clock import ManualClock, MINUTES_PER_DAY
from simulation.session import EXCHANGE_TZ, SessionPhase
from simulation.simulation import Simulation


def test_july_fourth_is_not_a_trading_day():
    assert is_trading_day(date(2024, 7, 4)) is False
    assert is_trading_day(date(2024, 7, 5)) is True  # Friday


def test_weekend_closed():
    assert is_trading_day(date(2024, 6, 1)) is False  # Saturday
    assert is_trading_day(date(2024, 6, 3)) is True  # Monday


def test_wall_to_session_minute_mapping():
    # 10:30 ET on a trading day → 60 minutes after 09:30
    now = datetime(2024, 6, 3, 10, 30, 15, tzinfo=EXCHANGE_TZ)
    assert wall_to_session_minute(now) == 60
    assert wall_to_session_minute(datetime(2024, 6, 3, 9, 30, 0, tzinfo=EXCHANGE_TZ)) == 0
    assert wall_to_session_minute(datetime(2024, 6, 3, 15, 59, 0, tzinfo=EXCHANGE_TZ)) == 389
    assert wall_to_session_minute(datetime(2024, 6, 3, 16, 0, 0, tzinfo=EXCHANGE_TZ)) is None
    assert wall_to_session_minute(datetime(2024, 7, 4, 10, 0, 0, tzinfo=EXCHANGE_TZ)) is None


def test_close_label_shows_1600_for_last_minute():
    assert close_label_for_session_minute(389) == "16:00"
    assert close_label_for_session_minute(0) == "09:30"
    assert close_label_for_session_minute(60) == "10:30"


def test_phase_from_calendar_holiday_and_pre_open():
    assert (
        phase_from_calendar(datetime(2024, 7, 4, 10, 0, tzinfo=EXCHANGE_TZ))
        == SessionPhase.CLOSED
    )
    assert (
        phase_from_calendar(datetime(2024, 6, 3, 9, 15, tzinfo=EXCHANGE_TZ))
        == SessionPhase.PRE_OPEN
    )
    assert (
        phase_from_calendar(datetime(2024, 6, 3, 11, 0, tzinfo=EXCHANGE_TZ))
        == SessionPhase.CONTINUOUS
    )


def test_next_open_skips_weekend():
    friday_after_close = datetime(2024, 5, 31, 17, 0, tzinfo=EXCHANGE_TZ)
    nxt = next_open(friday_after_close)
    assert nxt.date() == date(2024, 6, 3)
    assert nxt.hour == 9 and nxt.minute == 30


def test_session_bounds_regular_day():
    open_dt, close_dt = session_bounds(date(2024, 6, 3))
    assert open_dt.hour == 9 and open_dt.minute == 30
    assert close_dt.hour == 16 and close_dt.minute == 0


def test_live_runner_rejects_time_scale_in_production():
    sim = Simulation(
        Exchange(),
        [],
        companies={"ABC": build_companies()["ABC"]},
        days=1,
        economy=Economy(0.05),
    )
    with pytest.raises(ValueError, match="time_scale"):
        LiveRunner(sim, session_mode="nyse", time_scale=10.0, production=True)


def test_live_runner_catch_up_nyse(tmp_path):
    seed_everything(7)
    companies = build_companies()
    traders = build_traders(list(companies.keys()))[:40]
    sim = Simulation(
        Exchange(),
        traders,
        companies=companies,
        days=1,
        economy=Economy(0.05),
        enable_session_prints=True,
        enable_circuit_breakers=True,
        seed=7,
        live_mode=True,
    )
    clock = ManualClock(datetime(2024, 6, 3, 10, 30, 0, tzinfo=EXCHANGE_TZ))
    runner = LiveRunner(
        sim,
        clock=clock,
        session_mode="nyse",
        time_scale=1.0,
        runs_dir=tmp_path,
        auto_restore=False,
    )
    status = runner.poll()
    assert status.session_minute == 60
    assert status.target_tick == 60
    assert runner.simulation.current_tick <= 60
    assert status.phase == SessionPhase.CONTINUOUS.value
    assert status.time_label == "10:30"
    assert status.catching_up is True


def test_live_runner_closed_on_holiday(tmp_path):
    seed_everything(1)
    companies = build_companies()
    sim = Simulation(
        Exchange(),
        build_traders(list(companies.keys()))[:10],
        companies=companies,
        days=1,
        economy=Economy(0.05),
        seed=1,
        live_mode=True,
    )
    clock = ManualClock(datetime(2024, 7, 4, 11, 0, tzinfo=EXCHANGE_TZ))
    runner = LiveRunner(
        sim, clock=clock, session_mode="nyse", runs_dir=tmp_path, auto_restore=False
    )
    status = runner.poll()
    assert status.phase == SessionPhase.CLOSED.value
    assert status.target_tick is None
    assert status.next_open is not None


def test_live_runner_always_open_advances_with_scale(tmp_path):
    seed_everything(3)
    companies = build_companies()
    sim = Simulation(
        Exchange(),
        build_traders(list(companies.keys()))[:20],
        companies=companies,
        days=1,
        economy=Economy(0.05),
        seed=3,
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
    runner.poll()
    clock.sleep(5)
    status = runner.poll()
    assert status.target_tick == 5
    assert status.phase == SessionPhase.CONTINUOUS.value


def test_always_open_reanchors_when_sim_ahead_of_wall(tmp_path):
    """Checkpoint restore leaves current_tick ahead of a fresh epoch — keep trading."""
    seed_everything(11)
    companies = build_companies()
    sim = Simulation(
        Exchange(),
        build_traders(list(companies.keys()))[:20],
        companies=companies,
        days=1,
        economy=Economy(0.05),
        seed=11,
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
    runner.catchup_ticks_per_poll = 50  # this test needs a full catch-up in one poll
    runner.poll()
    clock.sleep(10)
    runner.poll()
    ahead = runner.simulation.current_tick
    assert ahead >= 10

    # Simulate a process restart: fresh epoch while sim tick stays ahead
    runner._epoch = clock.now()
    stuck = runner.poll()
    assert stuck.current_tick == ahead
    assert stuck.target_tick == ahead  # re-anchored, not stuck at ~0

    clock.sleep(3)
    moved = runner.poll()
    assert moved.target_tick == ahead + 3
    assert moved.current_tick == ahead + 3


def test_always_open_skips_huge_catchup_after_wall_jump(tmp_path):
    """Railway sleep freezes the process; on wake, don't replay hours of ticks."""
    seed_everything(13)
    companies = build_companies()
    sim = Simulation(
        Exchange(),
        build_traders(list(companies.keys()))[:20],
        companies=companies,
        days=1,
        economy=Economy(0.05),
        seed=13,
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
    runner.max_always_open_catchup = 5
    runner.catchup_ticks_per_poll = 3
    runner.poll()
    before = runner.simulation.current_tick
    # Jump wall clock by ~2 hours of sim minutes (time_scale=60 → 120 ticks)
    clock.sleep(120)
    status = runner.poll()
    # Re-anchored: advance at most max_always_open_catchup ticks, not +120
    assert status.current_tick - before <= runner.max_always_open_catchup
    assert status.phase == "continuous"
    assert status.catching_up is False


def test_catchup_is_budgeted_per_poll(tmp_path):
    """Small gaps still advance, but never more than catchup_ticks_per_poll at once."""
    seed_everything(17)
    companies = build_companies()
    sim = Simulation(
        Exchange(),
        build_traders(list(companies.keys()))[:20],
        companies=companies,
        days=1,
        economy=Economy(0.05),
        seed=17,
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
    runner.max_always_open_catchup = 30
    runner.catchup_ticks_per_poll = 2
    runner.poll()
    before = runner.simulation.current_tick
    clock.sleep(10)  # 10 sim minutes behind at scale=60
    status = runner.poll()
    assert status.current_tick - before <= runner.catchup_ticks_per_poll
    assert status.catching_up is True
