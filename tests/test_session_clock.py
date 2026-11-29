from datetime import datetime

from simulation.clock import ManualClock, RealClock, SimClock
from simulation.session import (
    EXCHANGE_TZ,
    SessionPhase,
    allows_matching,
    allows_new_orders,
    phase_from_wall_time,
)


def test_manual_clock_sleep_advances_without_waiting():
    clock = ManualClock(datetime(2024, 6, 3, 9, 29, 0, tzinfo=EXCHANGE_TZ))
    before = clock.now()
    clock.sleep(60)
    assert (clock.now() - before).total_seconds() == 60


def test_real_clock_is_timezone_aware():
    now = RealClock().now()
    assert now.tzinfo is not None
    assert str(now.tzinfo) in ("America/New_York", "EDT", "EST") or now.tzinfo.key == "America/New_York"


def test_phase_pre_open_continuous_closed():
    assert (
        phase_from_wall_time(datetime(2024, 6, 3, 9, 15, tzinfo=EXCHANGE_TZ))
        == SessionPhase.PRE_OPEN
    )
    assert (
        phase_from_wall_time(datetime(2024, 6, 3, 9, 30, tzinfo=EXCHANGE_TZ))
        == SessionPhase.OPENING_AUCTION
    )
    assert (
        phase_from_wall_time(datetime(2024, 6, 3, 10, 0, tzinfo=EXCHANGE_TZ))
        == SessionPhase.CONTINUOUS
    )
    assert (
        phase_from_wall_time(datetime(2024, 6, 3, 16, 0, tzinfo=EXCHANGE_TZ))
        == SessionPhase.CLOSING
    )
    assert (
        phase_from_wall_time(datetime(2024, 6, 3, 16, 1, tzinfo=EXCHANGE_TZ))
        == SessionPhase.CLOSED
    )
    # Saturday
    assert (
        phase_from_wall_time(datetime(2024, 6, 1, 10, 0, tzinfo=EXCHANGE_TZ))
        == SessionPhase.CLOSED
    )


def test_phase_policy_helpers():
    assert allows_new_orders(SessionPhase.PRE_OPEN)
    assert not allows_matching(SessionPhase.PRE_OPEN)
    assert allows_matching(SessionPhase.CONTINUOUS)
    assert not allows_new_orders(SessionPhase.CLOSED)


def test_sim_clock_still_works():
    clock = SimClock(0)
    assert clock.label() == "Day 1 09:30"


def test_session_controller_transitions():
    from engine.session_controller import SessionController

    clock = ManualClock(datetime(2024, 6, 3, 8, 59, tzinfo=EXCHANGE_TZ))
    ctrl = SessionController(clock, mode="nyse")
    assert ctrl.poll() == SessionPhase.CLOSED
    clock.set(datetime(2024, 6, 3, 9, 5, tzinfo=EXCHANGE_TZ))
    assert ctrl.poll() == SessionPhase.PRE_OPEN
    assert ctrl.transitioned
    clock.set(datetime(2024, 6, 3, 11, 0, tzinfo=EXCHANGE_TZ))
    assert ctrl.poll() == SessionPhase.CONTINUOUS


def test_session_controller_always_open():
    from engine.session_controller import SessionController

    clock = ManualClock(datetime(2024, 6, 1, 3, 0, tzinfo=EXCHANGE_TZ))  # Saturday night
    ctrl = SessionController(clock, mode="always_open")
    assert ctrl.poll() == SessionPhase.CONTINUOUS
