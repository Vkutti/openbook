"""FastAPI replay server for recorded runs.

  uvicorn api.app:app --reload
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from simulation.recorder import DEFAULT_RUNS_DIR
from simulation.run_store import iter_events, list_runs, load_meta, snapshot_at

app = FastAPI(title="Artificial Stock Exchange Replay", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

RUNS_DIR = Path(DEFAULT_RUNS_DIR)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/runs")
def get_runs():
    return list_runs(runs_dir=RUNS_DIR)


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    try:
        meta = load_meta(run_id, runs_dir=RUNS_DIR)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return meta


@app.get("/runs/{run_id}/snapshot")
def get_snapshot(
    run_id: str,
    t: int = Query(..., ge=0, description="Sim tick"),
    tape_limit: int = Query(50, ge=1, le=500),
    headline_limit: int = Query(20, ge=1, le=200),
):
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


@app.websocket("/runs/{run_id}/play")
async def play_run(websocket: WebSocket, run_id: str):
    await websocket.accept()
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

    speed = 1.0
    from_tick = meta.get("min_tick") or 0
    paused = False
    event_iter = iter_events(run_id, runs_dir=RUNS_DIR, from_tick=from_tick)
    last_tick = None

    try:
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive_text(), timeout=0.001)
                msg = json.loads(message)
                if msg.get("cmd") == "pause":
                    paused = True
                elif msg.get("cmd") == "resume":
                    paused = False
                elif msg.get("cmd") == "speed":
                    speed = max(0.1, float(msg.get("value", 1.0)))
                elif msg.get("cmd") == "seek":
                    from_tick = int(msg.get("tick", 0))
                    event_iter = iter_events(
                        run_id, runs_dir=RUNS_DIR, from_tick=from_tick
                    )
                    last_tick = None
                    await websocket.send_json({"type": "seeked", "tick": from_tick})
            except asyncio.TimeoutError:
                pass
            except WebSocketDisconnect:
                return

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
                delay = min(delay, 0.25)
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
