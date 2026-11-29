"""Legacy in-process hub still works when explicitly bootstrapped."""

from datetime import datetime

from engine.hub import HUB
from simulation.clock import ManualClock
from simulation.session import EXCHANGE_TZ


def test_hub_snapshot_and_series_direct():
    clock = ManualClock(datetime(2024, 6, 3, 10, 0, tzinfo=EXCHANGE_TZ))
    HUB.stop()
    HUB.bootstrap(
        seed=9,
        clock=clock,
        session_mode="always_open",
        min_act_sec=0.05,
        max_act_sec=0.05,
    )
    HUB.run_steps(40, step_sec=0.05)

    status = HUB.status()
    assert status["ok"] is True
    assert "ABC" in status["symbols"]

    snap = HUB.snapshot()
    assert snap["mode"] == "live"
    assert "ABC" in snap["books"]

    series = HUB.series_for("ABC")
    assert series["symbol"] == "ABC"
    assert len(series["points"]) > 0

    HUB.stop()


def test_hub_subscribe_receives_snapshot():
    clock = ManualClock(datetime(2024, 6, 3, 10, 0, tzinfo=EXCHANGE_TZ))
    HUB.stop()
    HUB.bootstrap(
        seed=5,
        clock=clock,
        session_mode="always_open",
        min_act_sec=0.05,
        max_act_sec=0.05,
    )
    HUB.run_steps(10, step_sec=0.05)
    q = HUB.subscribe()
    HUB.step_once()
    msg = q.get(timeout=1.0)
    assert msg["type"] == "snapshot"
    assert "books" in msg["snapshot"]
    HUB.unsubscribe(q)
    HUB.stop()
