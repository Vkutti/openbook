"""Phase 4: live day recorder, day store, API fan-out, observation contract."""

from __future__ import annotations

import io
import json
import time
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from api.app import app, create_app
from api.tail import EventTailer
from company.economy import Economy
from exchange.exchange import Exchange
from engine.live_runner import LiveRunner
from main import build_companies, build_traders, seed_everything
from simulation.clock import ManualClock
from simulation.day_store import (
    current_day_meta,
    list_days,
    load_day,
    snapshot_day,
)
from simulation.live_recorder import LiveDayRecorder, live_root
from simulation.session import EXCHANGE_TZ
from simulation.simulation import Simulation


def _small_sim(seed=11, days=1):
    seed_everything(seed)
    companies = build_companies()
    traders = build_traders(list(companies.keys()))[:30]
    return Simulation(
        Exchange(),
        traders,
        companies=companies,
        days=days,
        economy=Economy(0.05),
        enable_session_prints=True,
        enable_circuit_breakers=True,
        seed=seed,
        live_mode=True,
    )


def test_live_recorder_seed_always_null(tmp_path):
    rec = LiveDayRecorder(
        "2024-06-03",
        symbols=["ABC"],
        runs_dir=tmp_path,
        session_mode="nyse",
    )
    rec.emit("session", 0, phase="continuous", status="continuous")
    rec.flush_tick()
    meta = json.loads((live_root(tmp_path) / "2024-06-03" / "meta.json").read_text())
    assert meta["seed"] is None
    assert meta["mode"] == "live"
    rec.finalize({"seed": 999, "trade_count": 1})  # attempt to smuggle seed
    meta = json.loads((live_root(tmp_path) / "2024-06-03" / "meta.json").read_text())
    assert meta["seed"] is None
    assert meta["trade_count"] == 1


def test_live_recorder_append_and_index(tmp_path):
    rec = LiveDayRecorder("2024-06-04", symbols=["ABC", "NBK"], runs_dir=tmp_path)
    rec.emit("trade", 10, symbol="ABC", price=1.0, quantity=1)
    rec.flush_tick()
    rec.close()

    rec2 = LiveDayRecorder("2024-06-04", symbols=["ABC", "NBK"], runs_dir=tmp_path)
    rec2.emit("trade", 20, symbol="NBK", price=2.0, quantity=2)
    rec2.flush_tick()
    events = (live_root(tmp_path) / "2024-06-04" / "events.jsonl").read_text().strip().splitlines()
    assert len(events) == 2
    idx = json.loads((live_root(tmp_path) / "2024-06-04" / "ticks.idx").read_text())
    assert "10" in idx and "20" in idx
    rec2.close()


def test_live_runner_writes_book_session_events(tmp_path):
    sim = _small_sim(seed=21)
    clock = ManualClock(datetime(2024, 6, 3, 10, 30, tzinfo=EXCHANGE_TZ))
    runner = LiveRunner(
        sim,
        clock=clock,
        session_mode="nyse",
        runs_dir=tmp_path,
        auto_record=True,
    )
    with redirect_stdout(io.StringIO()):
        status = runner.poll()
    assert status.trading_date == "2024-06-03"
    assert status.session_minute == 60
    runner.close()

    day_dir = live_root(tmp_path) / "2024-06-03"
    lines = day_dir.joinpath("events.jsonl").read_text().strip().splitlines()
    types = {json.loads(l)["type"] for l in lines}
    assert "session" in types
    # book and/or bbo from sim samples
    assert "book" in types or "bbo" in types
    meta = json.loads(day_dir.joinpath("meta.json").read_text())
    assert meta["seed"] is None

    snap = snapshot_day("2024-06-03", meta.get("max_tick") or 0, runs_dir=tmp_path)
    assert snap["seed"] is None
    blob = json.dumps(snap)
    assert "fundamental" not in blob
    assert "magnitude" not in blob


def test_list_days_and_api(tmp_path):
    sim = _small_sim(seed=5)
    clock = ManualClock(datetime(2024, 6, 3, 11, 0, tzinfo=EXCHANGE_TZ))
    runner = LiveRunner(sim, clock=clock, session_mode="nyse", runs_dir=tmp_path)
    with redirect_stdout(io.StringIO()):
        runner.poll()
    runner.close()

    days = list_days(runs_dir=tmp_path)
    assert any(d["run_id"] == "2024-06-03" for d in days)
    assert all(d.get("seed") is None for d in days)

    create_app(runs_dir=tmp_path)
    # Point global runs dir used by routes
    import api.app as api_app

    api_app.RUNS_DIR = Path(tmp_path)
    client = TestClient(app)

    listed = client.get("/days").json()
    assert any(d["run_id"] == "2024-06-03" for d in listed)
    assert all(d.get("seed") is None for d in listed)

    meta = client.get("/days/2024-06-03").json()
    assert meta["seed"] is None
    assert "path" not in meta

    t = meta.get("max_tick") or 0
    snap = client.get("/days/2024-06-03/snapshot", params={"t": t}).json()
    assert snap["seed"] is None
    assert "books" in snap

    live = client.get("/live").json()
    assert live["seed"] is None
    live_snap = client.get("/live/snapshot").json()
    assert live_snap["seed"] is None


def test_event_tailer_fans_out(tmp_path):
    rec = LiveDayRecorder("2024-06-05", symbols=["ABC"], runs_dir=tmp_path)
    path = live_root(tmp_path) / "2024-06-05" / "events.jsonl"
    tailer = EventTailer(path, poll_sec=0.02)
    # start at beginning for this test
    tailer.set_path(path, from_start=True)
    q = tailer.subscribe()
    tailer.start()
    rec.emit("session", 0, phase="continuous")
    rec.flush_tick()
    # Give tailer a moment
    deadline = time.time() + 2.0
    got = None
    while time.time() < deadline:
        try:
            got = q.get(timeout=0.1)
            break
        except Exception:
            continue
    tailer.stop()
    rec.close()
    assert got is not None
    assert got["type"] == "event"
    assert got["event"]["type"] == "session"


def test_live_websocket_from_day_log(tmp_path):
    rec = LiveDayRecorder("2024-06-06", symbols=["ABC"], runs_dir=tmp_path)
    rec.emit("session", 0, phase="pre_open")
    rec.flush_tick()

    import api.app as api_app

    api_app.RUNS_DIR = Path(tmp_path)
    path = live_root(tmp_path) / "2024-06-06" / "events.jsonl"
    api_app.TAILER.set_path(path, from_start=False)
    api_app.TAILER.start()

    client = TestClient(app)
    with client.websocket_connect("/live/stream") as ws:
        meta = ws.receive_json()
        assert meta["type"] == "meta"
        assert meta["seed"] is None
        rec.emit("trade", 1, symbol="ABC", price=10.0, quantity=1)
        rec.flush_tick()
        saw = False
        for _ in range(30):
            msg = ws.receive_json()
            if msg.get("type") == "event" and msg["event"]["type"] == "trade":
                saw = True
                break
            if msg.get("type") == "ping":
                continue
        assert saw

    api_app.TAILER.stop()
    rec.close()
