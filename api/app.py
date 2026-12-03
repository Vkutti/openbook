"""FastAPI server — recorded replay + live market feed.

  uvicorn api.app:app --reload --host 127.0.0.1 --port 8000

Live matching runs in a background hub thread, never inside request handlers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from api.logging_setup import configure_logging
from api.settings import (
    cors_origin_regex,
    cors_origins,
    env_bool,
    max_websocket_connections,
    runs_dir,
    should_start_embedded_worker,
)
from api.tail import TAILER
from engine.hub import HUB
from engine.live_worker import WORKER
from simulation.day_store import (
    current_day_meta,
    day_events_path,
    day_summary_event,
    list_days,
    load_day,
    series_day,
    snapshot_day,
    strategies_day,
)
from simulation.calendar import next_open, phase_from_calendar
from simulation.clock import RealClock
from api.live_cache import get_cached_series, get_desk_bundle
from simulation.live_recorder import live_root
from simulation.portfolio_public import build_live_portfolio_payload
from simulation.recorder import DEFAULT_RUNS_DIR
from simulation.run_store import (
    iter_events,
    list_runs,
    load_meta,
    series_for_symbol,
    snapshot_at,
    strategy_stats,
)
from simulation.session import SessionPhase

log = logging.getLogger("ase-api")

RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
RUNS_DIR = Path(DEFAULT_RUNS_DIR)
ALLOWED_ORIGINS = cors_origins()
CORS_ORIGIN_REGEX = cors_origin_regex()

_ws_lock = threading.Lock()
_ws_clients = 0
_tail_poll_stop = threading.Event()
_tail_poll_thread: Optional[threading.Thread] = None


def _attach_tailer():
    """Point the shared tailer at the current live day log (if any)."""
    meta = current_day_meta(runs_dir=RUNS_DIR)
    if meta is None:
        return
    path = day_events_path(meta["run_id"], runs_dir=RUNS_DIR)
    TAILER.set_path(path, from_start=False)
    if not TAILER.running:
        TAILER.start()


def _start_tail_poller():
    """Re-attach to current.json periodically (worker may rotate the trading day)."""
    global _tail_poll_thread
    _tail_poll_stop.clear()

    def _loop():
        while not _tail_poll_stop.wait(15.0):
            try:
                _attach_tailer()
            except Exception as exc:  # noqa: BLE001
                log.warning("tail attach failed: %s", exc)

    _tail_poll_thread = threading.Thread(
        target=_loop, name="ase-tail-poll", daemon=True
    )
    _tail_poll_thread.start()


def _stop_tail_poller():
    _tail_poll_stop.set()
    if _tail_poll_thread is not None:
        _tail_poll_thread.join(timeout=2.0)


def _acquire_ws() -> bool:
    global _ws_clients
    limit = max_websocket_connections()
    with _ws_lock:
        if _ws_clients >= limit:
            return False
        _ws_clients += 1
        return True


def _release_ws():
    global _ws_clients
    with _ws_lock:
        _ws_clients = max(0, _ws_clients - 1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global RUNS_DIR
    configure_logging("ase-api")
    RUNS_DIR = runs_dir()
    RUNS_DIR.mkdir(parents=True, exist_ok=True)

    log.info(
        "api start runs_dir=%s production=%s cors=%s max_ws=%s embedded_worker=%s",
        RUNS_DIR,
        env_bool("ASE_PRODUCTION", False),
        ALLOWED_ORIGINS,
        max_websocket_connections(),
        should_start_embedded_worker(),
    )

    if should_start_embedded_worker():
        session = os.environ.get("ASE_SESSION", "nyse")
        scale = float(os.environ.get("ASE_TIME_SCALE", "1"))
        production = env_bool("ASE_PRODUCTION", False)
        seed_env = os.environ.get("ASE_SEED")
        seed = int(seed_env) if seed_env not in (None, "") else None
        WORKER.session_mode = session
        WORKER.time_scale = scale
        WORKER.production = production
        WORKER.seed = seed
        WORKER.runs_dir = RUNS_DIR
        WORKER.start()
        if env_bool("ASE_LIVE_HUB", False):
            hub_seed = seed if seed is not None else 42
            HUB.bootstrap(seed=hub_seed, session_mode=session)
            HUB.start()

    # Always tail the day log (worker may be a sibling container)
    _attach_tailer()
    _start_tail_poller()
    yield
    _stop_tail_poller()
    WORKER.stop()
    TAILER.stop()
    HUB.stop()
    try:
        from api.db import close_pool

        close_pool()
    except Exception:
        log.exception("db pool shutdown failed")
    log.info("api stop")


app = FastAPI(
    title="Artificial Stock Exchange",
    version="0.5.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


def _safe_run_id(run_id: str) -> str:
    if not RUN_ID_RE.match(run_id):
        raise HTTPException(status_code=400, detail="invalid run id")
    return run_id


@app.get("/health")
def health():
    """Liveness for Fly + desk.

    - HTTP 503 only when the embedded worker thread has died (ask Fly to recycle).
    - HTTP 200 while booting so the grace period can finish.
    - Body ``ok`` is true only when the market worker is ready (or not embedded).
    """
    from fastapi.responses import JSONResponse

    day = current_day_meta(runs_dir=RUNS_DIR)
    with _ws_lock:
        ws_clients = _ws_clients
    worker = WORKER.status()
    embedded = should_start_embedded_worker()
    market_ready = (not embedded) or bool(worker.get("ok"))
    worker_alive = (not embedded) or bool(worker.get("running"))
    body = {
        "ok": market_ready,
        "service": "ase",
        "version": "0.5.0",
        "live_worker": worker,
        "current_day": day.get("run_id") if day else None,
        "hub": HUB.status() if HUB.engine is not None else {"ok": False},
        "ws_clients": ws_clients,
        "ws_limit": max_websocket_connections(),
        "runs_dir_configured": True,
        "production": env_bool("ASE_PRODUCTION", False),
    }
    if embedded and not worker_alive:
        return JSONResponse(body, status_code=503)
    return body


@app.get("/session")
def get_session():
    """Public session clock for the desk UI (works when the market is closed)."""
    session_mode = os.environ.get("ASE_SESSION", "nyse")
    worker = WORKER.status()
    if worker.get("ok") and worker.get("session_mode"):
        session_mode = worker["session_mode"]

    now = RealClock().now()
    nxt = None

    if session_mode == "always_open":
        phase_value = SessionPhase.CONTINUOUS.value
        is_open = True
    else:
        if worker.get("ok") and worker.get("phase"):
            phase_value = worker["phase"]
        else:
            phase_value = phase_from_calendar(now).value
        is_open = phase_value in (
            SessionPhase.OPENING_AUCTION.value,
            SessionPhase.CONTINUOUS.value,
            SessionPhase.CLOSING.value,
        )
        if not is_open:
            nxt = worker.get("next_open")
            if not nxt:
                try:
                    nxt = next_open(now).isoformat()
                except RuntimeError:
                    nxt = None

    # Prefer the live pointer / worker day — avoid scanning every events.jsonl
    # for day_summary on each desk poll (that path is O(days × file size)).
    latest = current_day_meta(runs_dir=RUNS_DIR)
    latest_summary = None
    if latest and not is_open:
        try:
            latest_summary = day_summary_event(latest["run_id"], runs_dir=RUNS_DIR)
            latest_summary["seed"] = None
            latest_summary["available"] = True
        except (FileNotFoundError, json.JSONDecodeError, ValueError, OSError, KeyError):
            latest_summary = None
    if latest is None:
        days = list_days(runs_dir=RUNS_DIR)
        for day in reversed(days):
            if (day.get("max_tick") or 0) > 0:
                latest = day
                break
        if latest is None and days:
            latest = days[-1]

    return {
        "ok": True,
        "simulation": True,
        "label": "Simulated exchange — not a real market",
        "seed": None,
        "session_mode": session_mode,
        "phase": phase_value,
        "is_open": is_open,
        "now": now.isoformat(),
        "next_open": nxt,
        "worker": worker,
        "latest_day": (
            {k: v for k, v in latest.items() if k != "path"} if latest else None
        ),
        "latest_summary": latest_summary,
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


@app.get("/days/{trading_date}/summary")
def get_day_summary(trading_date: str):
    """Public daily summary (OHLC, strategy P&L, Sharpe). No agent names; seed null.

    Incomplete / in-progress days return ``available: false`` (HTTP 200) instead of 404
    so the desk and archive UIs can load without treating a missing close as an error.
    """
    trading_date = _safe_run_id(trading_date)
    try:
        load_day(trading_date, runs_dir=RUNS_DIR)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        summary = day_summary_event(trading_date, runs_dir=RUNS_DIR)
    except FileNotFoundError:
        return {
            "available": False,
            "trading_date": trading_date,
            "seed": None,
            "strategies": [],
            "symbols": {},
        }
    summary["seed"] = None
    summary["available"] = True
    blob = json.dumps(summary)
    for banned in ("fundamental_value", "fundamental_price", "magnitude"):
        if banned in blob:
            raise HTTPException(status_code=500, detail=f"observation leak: {banned}")
    return summary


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
    }


@app.get("/live/snapshot")
def live_snapshot(
    tape_limit: int = Query(50, ge=1, le=200),
    headline_limit: int = Query(40, ge=1, le=100),
):
    day = current_day_meta(runs_dir=RUNS_DIR)
    if day is not None:
        tick = int(day.get("max_tick") or 0)
        bundle = get_desk_bundle(
            day["run_id"],
            tick,
            runs_dir=RUNS_DIR,
            tape_limit=tape_limit,
            headline_limit=headline_limit,
        )
        snap = bundle["snapshot"]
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
        tick = int(day.get("max_tick") or 0)
        try:
            return get_cached_series(day["run_id"], symbol, tick, runs_dir=RUNS_DIR)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    if HUB.engine is not None:
        try:
            return HUB.series_for(symbol)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown symbol: {symbol}") from exc
    raise HTTPException(status_code=503, detail="no live series")


@app.get("/live/composite")
def live_composite():
    """Equal-weight mid composite + movers from one cached desk pass."""
    day = current_day_meta(runs_dir=RUNS_DIR)
    if day is None:
        raise HTTPException(status_code=503, detail="no live day")
    tick = int(day.get("max_tick") or 0)
    bundle = get_desk_bundle(day["run_id"], tick, runs_dir=RUNS_DIR)
    snap = bundle["snapshot"]
    return {
        "ok": True,
        "seed": None,
        "tick": snap.get("tick"),
        "points": snap.get("composite") or [],
        "movers": snap.get("movers") or [],
        "strategies": snap.get("strategies") or [],
    }


@app.get("/live/strategies")
def live_strategies():
    day = current_day_meta(runs_dir=RUNS_DIR)
    if day is not None:
        tick = int(day.get("max_tick") or 0)
        bundle = get_desk_bundle(day["run_id"], tick, runs_dir=RUNS_DIR)
        return {"strategies": bundle.get("strategies") or []}
    if HUB.engine is not None:
        view = HUB.snapshot()
        return {"strategies": view.get("strategies") or []}
    raise HTTPException(status_code=503, detail="no live strategies")


@app.get("/live/listings")
def live_listings():
    """Public company profiles (writeups) — no seed fundamentals."""
    from company.profiles_loader import load_all_profiles, public_slice

    profiles = load_all_profiles()
    listings = [public_slice(p) for p in profiles.values()]
    listings.sort(key=lambda row: (row["sector"], row["symbol"]))
    payload = {"ok": True, "count": len(listings), "listings": listings}
    _assert_observation_contract(payload)
    for banned in ("cash", "debt", "earnings", "revenue", "book", "shares", "dividend_yield"):
        blob = json.dumps(payload)
        if f'"{banned}"' in blob:
            raise HTTPException(status_code=500, detail=f"observation leak: {banned}")
    return payload


@app.get("/live/listings/{symbol}")
def live_listing(symbol: str):
    from company.profiles_loader import get_profile, public_slice

    symbol = symbol.upper()
    try:
        profile = get_profile(symbol)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"unknown symbol: {symbol}") from exc
    payload = {"ok": True, "listing": public_slice(profile)}
    _assert_observation_contract(payload)
    return payload


@app.get("/live/economy")
def live_economy():
    """Public macro regime snapshot for the desk."""
    # Prefer live worker simulation economy when available
    worker = WORKER.status()
    economy_view = None
    try:
        sim = getattr(getattr(WORKER, "runner", None), "simulation", None)
        if sim is not None and getattr(sim, "economy", None) is not None:
            economy_view = sim.economy.public_snapshot()
    except Exception:
        economy_view = None

    if economy_view is None and HUB.engine is not None:
        # Hub demo has no full Economy on engine — return neutral defaults
        from company.economy import Economy

        economy_view = Economy(0.05).public_snapshot()

    if economy_view is None:
        # Offline defaults so the desk can still render a regime chip
        from company.economy import Economy

        economy_view = Economy(0.05).public_snapshot()

    day = current_day_meta(runs_dir=RUNS_DIR)
    # Overlay last known flow/rate from day snapshot when worker economy unavailable
    if day is not None and WORKER.status().get("ok") is False:
        try:
            snap = snapshot_day(day["run_id"], int(day.get("max_tick") or 0), runs_dir=RUNS_DIR)
            if snap.get("flow_multiplier") is not None:
                economy_view["flow_multiplier"] = snap["flow_multiplier"]
            if snap.get("risk_free_rate") is not None:
                economy_view["risk_free_rate"] = snap["risk_free_rate"]
        except Exception:
            pass

    payload = {"ok": True, "economy": economy_view, "worker": worker}
    _assert_observation_contract(payload)
    return payload


@app.get("/live/portfolio")
def live_portfolio():
    """Simulated desk aggregate MTM — not a user wallet (Phase 3)."""
    day = current_day_meta(runs_dir=RUNS_DIR)
    trading_date = day["run_id"] if day else None
    sim = None
    phase = None
    try:
        runner = getattr(WORKER, "runner", None)
        sim = getattr(runner, "simulation", None)
        status = getattr(runner, "status", None)
        if status is not None:
            phase = getattr(status, "phase", None)
    except Exception:
        sim = None

    payload = build_live_portfolio_payload(
        simulation=sim,
        runs_dir=RUNS_DIR,
        trading_date=trading_date,
        phase=phase,
    )
    blob = json.dumps(payload).lower()
    for banned in ("fundamental_value", "fundamental_price", "magnitude", "trader_id", "fv_bias"):
        if banned in blob:
            raise HTTPException(status_code=500, detail=f"observation leak: {banned}")
    _assert_observation_contract(payload)
    return payload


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
    if not _acquire_ws():
        await websocket.close(code=1013, reason="too many websocket connections")
        log.warning("ws rejected live/stream limit=%s", max_websocket_connections())
        return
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

    try:
        if day is None and HUB.engine is not None:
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
    finally:
        _release_ws()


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
    if not _acquire_ws():
        await websocket.close(code=1013, reason="too many websocket connections")
        return
    await websocket.accept()
    if not RUN_ID_RE.match(run_id):
        await websocket.send_json({"type": "error", "detail": "invalid run id"})
        await websocket.close()
        _release_ws()
        return

    try:
        meta = load_meta(run_id, runs_dir=RUNS_DIR)
    except FileNotFoundError:
        await websocket.send_json({"type": "error", "detail": f"run not found: {run_id}"})
        await websocket.close()
        _release_ws()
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
    finally:
        _release_ws()


# --- Phase 4: auth + paper trading -------------------------------------------------

from pydantic import BaseModel, Field

from api.auth import (
    MAX_ORDER_NOTIONAL,
    MAX_ORDER_QTY,
    auth_mode,
    clear_session_cookie,
    current_user,
    enqueue_inbound,
    load_paper_account,
    mint_session,
    register_or_login,
    set_session_cookie,
)
from api.db import db_enabled
import uuid as _uuid


class LoginBody(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=4, max_length=128)


class OrderBody(BaseModel):
    symbol: str = Field(min_length=1, max_length=16)
    side: str = Field(pattern="(?i)^(BUY|SELL)$")
    type: str = Field(default="LIMIT", pattern="(?i)^(LIMIT|MARKET)$")
    quantity: int = Field(gt=0, le=MAX_ORDER_QTY)
    price: Optional[float] = None


@app.get("/auth/mode")
def auth_mode_info():
    return {
        "ok": True,
        "mode": auth_mode(),
        "database": db_enabled(),
        "supabase_login": auth_mode() == "supabase",
    }


@app.post("/auth/login")
def auth_login(body: LoginBody, response: Response):
    if auth_mode() == "supabase":
        raise HTTPException(
            status_code=400,
            detail="Supabase Auth is enabled — sign in from the UI with email/password",
        )
    user = register_or_login(body.username, body.password)
    token = mint_session(user["user_id"], user["username"])
    set_session_cookie(response, token)
    return {"ok": True, "user": user, "seed": None}


@app.post("/auth/logout")
def auth_logout(response: Response):
    clear_session_cookie(response)
    return {"ok": True}


class MePatchBody(BaseModel):
    username: Optional[str] = Field(default=None, min_length=2, max_length=32)


@app.get("/me")
def me(user: dict = Depends(current_user)):
    # Identity only — wallet lives on /me/portfolio (avoid double DB load on boot).
    return {
        "ok": True,
        "user": {
            "user_id": user["user_id"],
            "username": user.get("username"),
            "email": user.get("email"),
            "auth": user.get("auth") or auth_mode(),
        },
        "seed": None,
    }


@app.patch("/me")
def patch_me(body: MePatchBody, user: dict = Depends(current_user)):
    if body.username is None:
        raise HTTPException(status_code=400, detail="username required")
    from api.paper_store import update_username, using_postgres

    if auth_mode() == "supabase" and using_postgres():
        acct = update_username(user["user_id"], body.username)
        return {
            "ok": True,
            "user": {
                "user_id": user["user_id"],
                "username": acct["username"],
                "email": user.get("email"),
                "auth": user.get("auth") or auth_mode(),
            },
        }
    # file-mode: update paper JSON username
    account = load_paper_account(user["user_id"])
    name = body.username.strip().lower()
    account["username"] = name
    from api.auth import save_paper_account

    save_paper_account(account)
    return {
        "ok": True,
        "user": {
            "user_id": user["user_id"],
            "username": name,
            "email": user.get("email"),
            "auth": user.get("auth") or auth_mode(),
        },
    }


@app.get("/me/portfolio")
def me_portfolio(user: dict = Depends(current_user)):
    account = load_paper_account(user["user_id"])
    marks = {}
    day = current_day_meta(runs_dir=RUNS_DIR)
    if day is not None:
        try:
            bundle = get_desk_bundle(
                day["run_id"], int(day.get("max_tick") or 0), runs_dir=RUNS_DIR
            )
            books = (bundle.get("snapshot") or {}).get("books") or {}
            for sym, book in books.items():
                marks[sym] = book.get("mid") or book.get("last")
        except Exception:
            marks = {}
    holdings = []
    securities = 0.0
    for sym, qty in (account.get("shares") or {}).items():
        q = int(qty or 0)
        if q <= 0:
            continue
        mark = float(marks.get(sym) or 0.0)
        mv = q * mark
        securities += mv
        holdings.append(
            {
                "symbol": sym,
                "shares": q,
                "mark": mark,
                "market_value": round(mv, 2),
            }
        )
    cash = float(account.get("cash") or 0)
    reserved = float(account.get("reserved_cash") or 0)
    mtm = cash + securities
    return {
        "ok": True,
        "seed": None,
        "user_id": account["user_id"],
        "username": account.get("username"),
        "equity": {
            "mtm": round(mtm, 2),
            "cash": round(cash, 2),
            "reserved_cash": round(reserved, 2),
            "buying_power": round(max(0.0, cash - reserved), 2),
            "securities_value": round(securities, 2),
        },
        "holdings": holdings,
        "open_orders": account.get("open_orders") or [],
        "fills": (account.get("fills") or [])[-50:],
    }


@app.get("/me/fills")
def me_fills(user: dict = Depends(current_user)):
    account = load_paper_account(user["user_id"])
    return {"ok": True, "seed": None, "fills": account.get("fills") or []}


def _file_inbound_status(user_id: str, limit: int = 40) -> list[dict]:
    """Best-effort inbound view for file-mode paper (pending + processed JSONL)."""
    from api.auth import inbound_orders_path
    from simulation.paper_bridge import accounts_dir

    out = []
    pending_path = inbound_orders_path()
    if pending_path.is_file():
        for line in pending_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("user_id") != user_id:
                continue
            out.append(
                {
                    "id": row.get("order_id"),
                    "order_id": row.get("order_id"),
                    "action": row.get("action") or "submit",
                    "symbol": row.get("symbol"),
                    "side": row.get("side"),
                    "type": row.get("type"),
                    "quantity": row.get("quantity"),
                    "price": row.get("price"),
                    "status": "pending",
                    "error": None,
                }
            )
    processed = accounts_dir() / "inbound_processed.jsonl"
    if processed.is_file():
        lines = processed.read_text(encoding="utf-8").splitlines()
        for line in reversed(lines):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("user_id") != user_id:
                continue
            out.append(
                {
                    "id": row.get("order_id"),
                    "order_id": row.get("order_id"),
                    "action": row.get("action") or "submit",
                    "symbol": row.get("symbol"),
                    "side": row.get("side"),
                    "type": row.get("type"),
                    "quantity": row.get("quantity"),
                    "price": row.get("price"),
                    "status": "done" if row.get("applied") else "failed",
                    "error": row.get("error"),
                }
            )
            if len(out) >= limit:
                break
    return out[:limit]


@app.get("/me/orders")
def me_orders(user: dict = Depends(current_user)):
    from api.paper_store import list_open_orders, list_recent_inbound, using_postgres

    if auth_mode() == "supabase" and using_postgres():
        open_orders = list_open_orders(user["user_id"])
        inbound = list_recent_inbound(user["user_id"])
    else:
        account = load_paper_account(user["user_id"])
        open_orders = account.get("open_orders") or []
        inbound = _file_inbound_status(user["user_id"])
    return {
        "ok": True,
        "seed": None,
        "open_orders": open_orders,
        "inbound": inbound,
    }


def _book_mark(symbol: str) -> dict:
    day = current_day_meta(runs_dir=RUNS_DIR)
    if day is None:
        return {}
    try:
        bundle = get_desk_bundle(
            day["run_id"], int(day.get("max_tick") or 0), runs_dir=RUNS_DIR
        )
        return ((bundle.get("snapshot") or {}).get("books") or {}).get(symbol) or {}
    except Exception:
        return {}


def _working_qty(account: dict, symbol: str, side: str) -> float:
    total = 0.0
    for o in account.get("open_orders") or []:
        if str(o.get("symbol") or "").upper() != symbol:
            continue
        if str(o.get("side") or "").upper() != side:
            continue
        total += float(o.get("remaining") or o.get("quantity") or 0)
    return total


@app.post("/orders")
def place_paper_order(body: OrderBody, user: dict = Depends(current_user)):
    symbol = body.symbol.upper()
    side = body.side.upper()
    otype = body.type.upper()
    if otype == "LIMIT" and body.price is None:
        raise HTTPException(status_code=400, detail="limit orders require price")
    if body.quantity > MAX_ORDER_QTY:
        raise HTTPException(status_code=400, detail="quantity exceeds max")
    px = float(body.price) if body.price is not None else None
    if px is not None and px * body.quantity > MAX_ORDER_NOTIONAL:
        raise HTTPException(status_code=400, detail="notional exceeds max")
    account = load_paper_account(user["user_id"])
    fee_cushion = 1.0 + 0.001  # Simulation.fee_rate
    book = _book_mark(symbol)
    if side == "BUY":
        est = px if px is not None else 0.0
        if est <= 0:
            est = float(book.get("best_ask") or book.get("mid") or book.get("last") or 0)
        if otype == "MARKET" and est <= 0:
            raise HTTPException(status_code=400, detail="no usable mark for market buy")
        if est <= 0:
            raise HTTPException(status_code=400, detail="no usable mark for buy")
        reserved = float(account.get("reserved_cash") or 0)
        free_cash = max(0.0, float(account.get("cash") or 0) - reserved)
        need = est * body.quantity * fee_cushion
        if need > free_cash:
            raise HTTPException(status_code=400, detail="insufficient buying power")
    else:
        owned = int((account.get("shares") or {}).get(symbol) or 0)
        working_sells = _working_qty(account, symbol, "SELL")
        free_shares = max(0, owned - int(working_sells))
        if body.quantity > free_shares:
            raise HTTPException(status_code=400, detail="insufficient free shares")
        if otype == "MARKET":
            bid = float(book.get("best_bid") or book.get("mid") or book.get("last") or 0)
            if bid <= 0:
                raise HTTPException(status_code=400, detail="no usable mark for market sell")

    order_id = str(_uuid.uuid4())
    payload = {
        "order_id": order_id,
        "user_id": user["user_id"],
        "username": user["username"],
        "symbol": symbol,
        "side": side,
        "type": otype,
        "quantity": int(body.quantity),
        "price": px,
        "action": "submit",
        "enqueued_at": time.time(),
    }
    enqueue_inbound(payload)
    return {"ok": True, "order": payload, "status": "queued", "seed": None}


@app.delete("/orders/{order_id}")
def cancel_paper_order(
    order_id: str,
    user: dict = Depends(current_user),
    symbol: Optional[str] = Query(None, min_length=1, max_length=16),
):
    """Queue a cancel. Always mint a new inbound UUID — never reuse the submit id.

    Also supersedes matching pending/processing submit rows so cancel-before-apply works.
    """
    from api.paper_store import cancel_pending_submits, list_open_orders, using_postgres

    sym = (symbol or "").upper() or None
    account = load_paper_account(user["user_id"])
    open_orders = []
    if using_postgres():
        try:
            open_orders = list_open_orders(user["user_id"])
        except Exception:
            open_orders = account.get("open_orders") or []
    else:
        open_orders = account.get("open_orders") or []

    matched = None
    for o in open_orders:
        if (
            o.get("id") == order_id
            or o.get("order_id") == order_id
            or o.get("client_order_id") == order_id
            or str(o.get("id", "")).endswith(f":{order_id}")
        ):
            matched = o
            sym = sym or o.get("symbol")
            break
    if not sym:
        raise HTTPException(status_code=400, detail="symbol required to cancel")

    superseded = 0
    if using_postgres():
        try:
            superseded = cancel_pending_submits(
                user["user_id"], symbol=sym, client_order_id=order_id
            )
        except Exception:
            superseded = 0

    cancel_id = str(_uuid.uuid4())
    payload = {
        "order_id": cancel_id,
        "client_order_id": order_id,
        "target_order_id": (matched or {}).get("order_id") or order_id,
        "user_id": user["user_id"],
        "username": user["username"],
        "symbol": sym,
        "action": "cancel",
        "enqueued_at": time.time(),
    }
    enqueue_inbound(payload)
    return {
        "ok": True,
        "cancelled": order_id,
        "cancel_id": cancel_id,
        "symbol": sym,
        "superseded_pending": superseded,
        "seed": None,
    }


def create_app(runs_dir: Optional[Path] = None):
    global RUNS_DIR
    if runs_dir is not None:
        RUNS_DIR = Path(runs_dir)
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.app:app", host="127.0.0.1", port=8000, reload=True)
