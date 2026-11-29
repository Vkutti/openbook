import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from main import run_simulation
from simulation.run_store import iter_events, list_runs, load_meta, snapshot_at
from api.app import create_app


def _record(tmp_path, days=1, seed=7):
    result = run_simulation(
        days=days,
        seed=seed,
        plot=False,
        record=True,
        runs_dir=tmp_path,
    )
    return result


def test_record_writes_jsonl_and_index(tmp_path):
    result = _record(tmp_path)
    run_id = result["run_id"]
    run_dir = Path(result["run_dir"])
    assert (run_dir / "events.jsonl").is_file()
    assert (run_dir / "meta.json").is_file()
    assert (run_dir / "ticks.idx").is_file()

    meta = load_meta(run_id, runs_dir=tmp_path)
    assert meta["seed"] == 7
    assert meta["days"] == 1
    assert meta["event_count"] > 0
    assert "ABC" in meta["symbols"]

    types = set()
    for event in iter_events(run_id, runs_dir=tmp_path):
        types.add(event["type"])
        if event["type"] == "headline":
            assert "magnitude" not in event
            assert "company" not in event
        if event["type"] == "bbo":
            assert "fundamental_price" not in event
            assert "fundamental_value" not in event
            assert "company" not in event

    assert "trade" in types
    assert "bbo" in types
    assert "auction" in types


def test_recorded_trades_deterministic(tmp_path):
    a = _record(tmp_path / "a", seed=7)
    b = _record(tmp_path / "b", seed=7)

    def trade_key(run_id, root):
        return [
            (e["tick"], e["symbol"], e["price"], e["quantity"])
            for e in iter_events(run_id, runs_dir=root)
            if e["type"] == "trade"
        ]

    assert trade_key(a["run_id"], tmp_path / "a") == trade_key(b["run_id"], tmp_path / "b")


def test_snapshot_round_trip(tmp_path):
    result = _record(tmp_path, seed=7)
    run_id = result["run_id"]
    meta = load_meta(run_id, runs_dir=tmp_path)
    mid_tick = (meta["min_tick"] + meta["max_tick"]) // 2
    snap = snapshot_at(run_id, mid_tick, runs_dir=tmp_path)
    assert snap["run_id"] == run_id
    assert snap["tick"] == mid_tick
    assert "ABC" in snap["books"]
    book = snap["books"]["ABC"]
    assert "bid_depth" in book
    assert "ask_depth" in book
    for h in snap["headlines"]:
        assert "magnitude" not in h


def test_list_runs(tmp_path):
    _record(tmp_path, seed=3)
    runs = list_runs(runs_dir=tmp_path)
    assert len(runs) >= 1


def test_fastapi_list_and_snapshot(tmp_path):
    result = _record(tmp_path, seed=11)
    run_id = result["run_id"]
    app = create_app(runs_dir=tmp_path)
    client = TestClient(app)

    assert client.get("/health").json()["ok"] is True
    runs = client.get("/runs").json()
    assert any(r["run_id"] == run_id for r in runs)
    assert all("path" not in r for r in runs)

    meta = client.get(f"/runs/{run_id}").json()
    assert meta["seed"] == 11
    assert "path" not in meta

    t = meta["max_tick"] or 0
    snap = client.get(f"/runs/{run_id}/snapshot", params={"t": t}).json()
    assert snap["tick"] == t
    assert "books" in snap

    series = client.get(f"/runs/{run_id}/series", params={"symbol": "ABC"}).json()
    assert series["symbol"] == "ABC"
    assert len(series["points"]) > 0
    assert all("fundamental" not in p for p in series["points"])

    strategies = client.get(f"/runs/{run_id}/strategies").json()
    assert "strategies" in strategies

    assert client.get("/runs/bad id!").status_code == 400
    missing = client.get("/runs/does-not-exist")
    assert missing.status_code == 404


def test_websocket_play_streams_events(tmp_path):
    result = _record(tmp_path, seed=13)
    run_id = result["run_id"]
    app = create_app(runs_dir=tmp_path)
    client = TestClient(app)

    with client.websocket_connect(f"/runs/{run_id}/play") as ws:
        first = ws.receive_json()
        assert first["type"] == "meta"
        assert first["run_id"] == run_id
        ws.send_text(json.dumps({"cmd": "speed", "value": 1000}))
        saw_event = False
        for _ in range(50):
            msg = ws.receive_json()
            if msg["type"] == "event":
                saw_event = True
                assert "tick" in msg["event"]
                break
            if msg["type"] == "eof":
                break
        assert saw_event
