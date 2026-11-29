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


def test_live_runner_catch_up_nyse():
    seed_everything(7)
    companies = build_companies()
    # Small trader set for speed — still exercises pacing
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
    # Start mid-morning: should catch up from tick 0 → 60 without sleeping per tick
    clock = ManualClock(datetime(2024, 6, 3, 10, 30, 0, tzinfo=EXCHANGE_TZ))
    runner = LiveRunner(sim, clock=clock, session_mode="nyse", time_scale=1.0)
    status = runner.poll()
    assert status.session_minute == 60
    assert status.target_tick == 60
    # advance_to(60) processes events with tick <= 60
    assert sim.current_tick <= 60
    assert status.phase == SessionPhase.CONTINUOUS.value
    assert status.time_label == "10:30"
    assert status.catching_up is True


def test_live_runner_closed_on_holiday():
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
    runner = LiveRunner(sim, clock=clock, session_mode="nyse")
    status = runner.poll()
    assert status.phase == SessionPhase.CLOSED.value
    assert status.target_tick is None
    assert status.next_open is not None


def test_live_runner_always_open_advances_with_scale():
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
        sim, clock=clock, session_mode="always_open", time_scale=60.0
    )  # 1 wall sec → 1 sim minute
    runner.poll()  # epoch set
    clock.sleep(5)  # 5 wall seconds → 5 sim minutes at scale 60? 
    # elapsed * scale / 60 = session minutes: 5 * 60 / 60 = 5
    status = runner.poll()
    assert status.target_tick == 5
    assert status.phase == SessionPhase.CONTINUOUS.value
