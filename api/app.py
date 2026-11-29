"""FastAPI server — recorded replay + live market feed.

  uvicorn api.app:app --reload --host 127.0.0.1 --port 8000

Live matching runs in a background hub thread, never inside request handlers.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from api.tail import TAILER
from engine.hub import HUB
from engine.live_worker import WORKER
from simulation.day_store import (
    current_day_meta,
    day_events_path,
    list_days,
    load_day,
    series_day,
    snapshot_day,
    strategies_day,
)
from simulation.live_recorder import live_root
from simulation.recorder import DEFAULT_RUNS_DIR
from simulation.run_store import (
    iter_events,
    list_runs,
    load_meta,
    series_for_symbol,
    snapshot_at,
    strategy_stats,
)

# Local UI origins only — keep API reachable for Vite without wide-open credentials.
ALLOWED_ORIGINS = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
]

RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
RUNS_DIR = Path(DEFAULT_RUNS_DIR)


def _attach_tailer():
    """Point the shared tailer at the current live day log (if any)."""
    meta = current_day_meta(runs_dir=RUNS_DIR)
    if meta is None:
        return
    path = day_events_path(meta["run_id"], runs_dir=RUNS_DIR)
    TAILER.set_path(path, from_start=False)
    if not TAILER.running:
        TAILER.start()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ASE_LIVE=0 → replay-only (tests). ASE_LIVE=1 → file-writing worker + tailer.
    # ASE_LIVE_HUB=1 → also start legacy in-process hub (optional).
    # ASE_SESSION=nyse|always_open (switch kept).
    if os.environ.get("ASE_LIVE", "1") != "0":
        session = os.environ.get("ASE_SESSION", "nyse")
        scale = float(os.environ.get("ASE_TIME_SCALE", "1"))
        production = os.environ.get("ASE_PRODUCTION", "0") == "1"
        # Live is unseeded unless ASE_SEED is explicitly set for local/dev.
        seed_env = os.environ.get("ASE_SEED")
        seed = int(seed_env) if seed_env not in (None, "") else None
        WORKER.session_mode = session
        WORKER.time_scale = scale
        WORKER.production = production
        WORKER.seed = seed
        WORKER.runs_dir = RUNS_DIR
        WORKER.start()
        _attach_tailer()
        if os.environ.get("ASE_LIVE_HUB", "0") == "1":
            hub_seed = seed if seed is not None else 42
            HUB.bootstrap(seed=hub_seed, session_mode=session)
            HUB.start()
    yield
    WORKER.stop()
    TAILER.stop()
    HUB.stop()


app = FastAPI(
    title="Artificial Stock Exchange",
    version="0.4.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)


def _safe_run_id(run_id: str) -> str:
    if not RUN_ID_RE.match(run_id):
        raise HTTPException(status_code=400, detail="invalid run id")
    return run_id


@app.get("/health")
def health():
    day = current_day_meta(runs_dir=RUNS_DIR)
    return {
        "ok": True,
        "service": "ase",
        "live_worker": WORKER.status(),
        "current_day": day.get("run_id") if day else None,
        "hub": HUB.status() if HUB.engine is not None else {"ok": False},
    }


@app.get("/days")
def get_days():
    days = list_days(runs_dir=RUNS_DIR)
    for d in days:
        d.pop("path", None)
        d["seed"] = None
    return days


@app.get("/days/{trading_date}")
def get_day(trading_date: str):
    trading_date = _safe_run_id(trading_date)
    try:
        meta = load_day(trading_date, runs_dir=RUNS_DIR)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    meta.pop("path", None)
    meta["seed"] = None
    return meta


@app.get("/days/{trading_date}/snapshot")
def get_day_snapshot(
    trading_date: str,
    t: int = Query(..., ge=0),
    tape_limit: int = Query(50, ge=1, le=200),
    headline_limit: int = Query(20, ge=1, le=100),
):
    trading_date = _safe_run_id(trading_date)
    try:
        snap = snapshot_day(
            trading_date,
            t,
            runs_dir=RUNS_DIR,
            tape_limit=tape_limit,
            headline_limit=headline_limit,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    snap["seed"] = None
    _assert_observation_contract(snap)
    return snap


@app.get("/days/{trading_date}/series")
def get_day_series(
    trading_date: str,
    symbol: str = Query(..., min_length=1, max_length=16),
    t: Optional[int] = Query(None, ge=0),
):
    trading_date = _safe_run_id(trading_date)
    symbol = symbol.upper()
    try:
        meta = load_day(trading_date, runs_dir=RUNS_DIR)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if symbol not in (meta.get("symbols") or []):
        raise HTTPException(status_code=404, detail=f"symbol not in day: {symbol}")
    return series_day(trading_date, symbol, runs_dir=RUNS_DIR, to_tick=t)


@app.get("/live")
def live_status():
    day = current_day_meta(runs_dir=RUNS_DIR)
    worker = WORKER.status()
    if day is None and not worker.get("ok"):
        # Fallback: legacy in-process hub
        hub = HUB.status()
        if hub.get("ok"):
            return {**hub, "source": "hub", "seed": None}
        raise HTTPException(status_code=503, detail="no live day yet")
    return {
        "ok": True,
        "source": "day_log",
        "seed": None,
        "worker": worker,
        "day": {k: v for k, v in (day or {}).items() if k != "path"},
        "live_dir": str(live_root(RUNS_DIR)),
    }


@app.get("/live/snapshot")
def live_snapshot(tape_limit: int = Query(50, ge=1, le=200)):
    day = current_day_meta(runs_dir=RUNS_DIR)
    if day is not None:
        tick = int(day.get("max_tick") or 0)
        snap = snapshot_day(
            day["run_id"], tick, runs_dir=RUNS_DIR, tape_limit=tape_limit
        )
        snap["seed"] = None
        _assert_observation_contract(snap)
        return snap
    if HUB.engine is not None:
        view = HUB.snapshot()
        view["seed"] = None
        if tape_limit < len(view.get("tape") or []):
            view = {**view, "tape": view["tape"][:tape_limit]}
        return view
    raise HTTPException(status_code=503, detail="no live snapshot")


@app.get("/live/series")
def live_series(symbol: str = Query(..., min_length=1, max_length=16)):
    symbol = symbol.upper()
    day = current_day_meta(runs_dir=RUNS_DIR)
    if day is not None:
        try:
            return series_day(day["run_id"], symbol, runs_dir=RUNS_DIR)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    if HUB.engine is not None:
        try:
            return HUB.series_for(symbol)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown symbol: {symbol}") from exc
    raise HTTPException(status_code=503, detail="no live series")


@app.get("/live/strategies")
def live_strategies():
    day = current_day_meta(runs_dir=RUNS_DIR)
    if day is not None:
        return strategies_day(day["run_id"], runs_dir=RUNS_DIR)
    if HUB.engine is not None:
        view = HUB.snapshot()
        return {"strategies": view.get("strategies") or []}
    raise HTTPException(status_code=503, detail="no live strategies")


def _assert_observation_contract(snap: dict):
    """Fail closed if a private field leaks into a public snapshot."""
    blob = json.dumps(snap)
    for banned in ("fundamental_value", "fundamental_price", "magnitude"):
        if banned in blob:
            raise HTTPException(status_code=500, detail=f"observation leak: {banned}")
    if snap.get("seed") not in (None,):
        # Live endpoints must never expose a seed
        if snap.get("mode") == "live":
            raise HTTPException(status_code=500, detail="observation leak: seed")


@app.websocket("/live/stream")
async def live_stream(websocket: WebSocket):
    await websocket.accept()
    day = current_day_meta(runs_dir=RUNS_DIR)
    _attach_tailer()

    await websocket.send_json(
        {
            "type": "meta",
            "seed": None,
            "source": "day_log" if day else "pending",
            "trading_date": day.get("run_id") if day else None,
            "symbols": (day or {}).get("symbols"),
            "max_tick": (day or {}).get("max_tick"),
        }
    )

    if day is None and HUB.engine is not None:
        # Legacy hub fan-out
        q = HUB.subscribe()
        try:
            while True:
                import queue as queue_mod

                def _pull():
                    try:
                        return q.get(timeout=1.0)
                    except queue_mod.Empty:
                        return None

                msg = await asyncio.to_thread(_pull)
                if msg is None:
                    await websocket.send_json({"type": "ping"})
                    continue
                await websocket.send_json(msg)
        except WebSocketDisconnect:
            return
        finally:
            HUB.unsubscribe(q)
        return

    q = TAILER.subscribe()

    def _pull():
        import queue as queue_mod

        try:
            return q.get(timeout=1.0)
        except queue_mod.Empty:
            return None

    try:
        while True:
            msg = await asyncio.to_thread(_pull)
            if msg is None:
                try:
                    await websocket.send_json({"type": "ping"})
                except WebSocketDisconnect:
                    return
                continue
            try:
                await websocket.send_json(msg)
            except WebSocketDisconnect:
                return
    except WebSocketDisconnect:
        return
    finally:
        TAILER.unsubscribe(q)


@app.get("/runs")
def get_runs():
    runs = list_runs(runs_dir=RUNS_DIR)
    # Strip absolute filesystem paths from public responses
    for r in runs:
        r.pop("path", None)
    return runs


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    run_id = _safe_run_id(run_id)
    try:
        meta = load_meta(run_id, runs_dir=RUNS_DIR)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    meta.pop("path", None)
    return meta


@app.get("/runs/{run_id}/snapshot")
def get_snapshot(
    run_id: str,
    t: int = Query(..., ge=0, description="Sim tick"),
    tape_limit: int = Query(50, ge=1, le=200),
    headline_limit: int = Query(20, ge=1, le=100),
):
    run_id = _safe_run_id(run_id)
    try:
        return snapshot_at(
            run_id,
            t,
            runs_dir=RUNS_DIR,
            tape_limit=tape_limit,
            headline_limit=headline_limit,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/runs/{run_id}/series")
def get_series(
    run_id: str,
    symbol: str = Query(..., min_length=1, max_length=16),
    t: Optional[int] = Query(None, ge=0, description="Optional end tick"),
):
    run_id = _safe_run_id(run_id)
    symbol = symbol.upper()
    try:
        meta = load_meta(run_id, runs_dir=RUNS_DIR)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if symbol not in (meta.get("symbols") or []):
        raise HTTPException(status_code=404, detail=f"symbol not in run: {symbol}")
    return series_for_symbol(run_id, symbol, runs_dir=RUNS_DIR, to_tick=t)


@app.get("/runs/{run_id}/strategies")
def get_strategies(
    run_id: str,
    t: Optional[int] = Query(None, ge=0),
):
    run_id = _safe_run_id(run_id)
    try:
        load_meta(run_id, runs_dir=RUNS_DIR)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return strategy_stats(run_id, runs_dir=RUNS_DIR, to_tick=t)


@app.websocket("/runs/{run_id}/play")
async def play_run(websocket: WebSocket, run_id: str):
    await websocket.accept()
    if not RUN_ID_RE.match(run_id):
        await websocket.send_json({"type": "error", "detail": "invalid run id"})
        await websocket.close()
        return

    try:
        meta = load_meta(run_id, runs_dir=RUNS_DIR)
    except FileNotFoundError:
        await websocket.send_json({"type": "error", "detail": f"run not found: {run_id}"})
        await websocket.close()
        return

    await websocket.send_json(
        {
            "type": "meta",
            "run_id": run_id,
            "seed": meta.get("seed"),
            "days": meta.get("days"),
            "symbols": meta.get("symbols"),
            "min_tick": meta.get("min_tick"),
            "max_tick": meta.get("max_tick"),
        }
    )

    speed = 8.0
    from_tick = meta.get("min_tick") or 0
    paused = False
    event_iter = iter_events(run_id, runs_dir=RUNS_DIR, from_tick=from_tick)
    last_tick = None

    try:
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive_text(), timeout=0.001)
                msg = json.loads(message)
                cmd = msg.get("cmd")
                if cmd == "pause":
                    paused = True
                elif cmd == "resume":
                    paused = False
                elif cmd == "speed":
                    speed = max(0.25, min(120.0, float(msg.get("value", 1.0))))
                elif cmd == "seek":
                    from_tick = max(0, int(msg.get("tick", 0)))
                    event_iter = iter_events(
                        run_id, runs_dir=RUNS_DIR, from_tick=from_tick
                    )
                    last_tick = None
                    await websocket.send_json({"type": "seeked", "tick": from_tick})
            except asyncio.TimeoutError:
                pass
            except WebSocketDisconnect:
                return
            except (TypeError, ValueError, json.JSONDecodeError):
                await websocket.send_json({"type": "error", "detail": "bad command"})
                continue

            if paused:
                await asyncio.sleep(0.05)
                continue

            try:
                event = next(event_iter)
            except StopIteration:
                await websocket.send_json({"type": "eof"})
                break

            tick = event["tick"]
            if last_tick is not None and tick > last_tick and speed > 0:
                delay = max(0.0, (tick - last_tick) / (390.0 * speed))
                delay = min(delay, 0.2)
                if delay > 0:
                    await asyncio.sleep(delay)
            last_tick = tick
            await websocket.send_json({"type": "event", "event": event})
    except WebSocketDisconnect:
        return


def create_app(runs_dir: Optional[Path] = None):
    global RUNS_DIR
    if runs_dir is not None:
        RUNS_DIR = Path(runs_dir)
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.app:app", host="127.0.0.1", port=8000, reload=True)
