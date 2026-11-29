"""Full-state checkpoints for live recovery (no seed dependency).

A checkpoint captures the Simulation object graph plus ``random`` / ``numpy``
RNG states. On restore we never rebuild from the event log — we unpickle and
truncate the day's JSONL back to the checkpoint tick.
"""

from __future__ import annotations

import json
import pickle
import random
import time
from pathlib import Path
from typing import Optional

import numpy as np

CHECKPOINT_VERSION = 1


def checkpoint_dir(run_dir: Path) -> Path:
    d = Path(run_dir) / "checkpoints"
    d.mkdir(parents=True, exist_ok=True)
    return d


def checkpoint_path(run_dir: Path, tick: int) -> Path:
    return checkpoint_dir(run_dir) / f"tick_{int(tick):06d}.pkl"


def latest_pointer_path(run_dir: Path) -> Path:
    return checkpoint_dir(run_dir) / "latest.json"


def save_checkpoint(simulation, run_dir: Path, tick: Optional[int] = None) -> Path:
    """Serialize full engine state. Detaches recorder for the pickle only."""
    run_dir = Path(run_dir)
    tick = int(simulation.current_tick if tick is None else tick)
    path = checkpoint_path(run_dir, tick)
    tmp = path.with_suffix(".pkl.tmp")

    recorder = simulation.recorder
    simulation.recorder = None
    try:
        payload = {
            "version": CHECKPOINT_VERSION,
            "tick": tick,
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "random_state": random.getstate(),
            "np_random_state": np.random.get_state(),
            "simulation": simulation,
        }
        with open(tmp, "wb") as f:
            pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(path)
    finally:
        simulation.recorder = recorder

    pointer = {
        "tick": tick,
        "path": path.name,
        "saved_at": payload["saved_at"],
        "version": CHECKPOINT_VERSION,
    }
    ptr_tmp = latest_pointer_path(run_dir).with_suffix(".json.tmp")
    with open(ptr_tmp, "w", encoding="utf-8") as f:
        json.dump(pointer, f, indent=2)
    ptr_tmp.replace(latest_pointer_path(run_dir))
    return path


def load_latest_checkpoint(run_dir: Path):
    """Return (simulation, tick) from latest checkpoint, or None."""
    run_dir = Path(run_dir)
    ptr = latest_pointer_path(run_dir)
    if not ptr.is_file():
        return None
    with open(ptr, encoding="utf-8") as f:
        info = json.load(f)
    path = checkpoint_dir(run_dir) / info["path"]
    if not path.is_file():
        # Fall back to explicit tick file
        path = checkpoint_path(run_dir, info["tick"])
    if not path.is_file():
        return None
    return load_checkpoint(path)


def load_checkpoint(path: Path):
    """Restore RNG + Simulation from a checkpoint file.

    Returns ``(simulation, tick)``. Caller must re-attach a recorder if needed.
    """
    path = Path(path)
    with open(path, "rb") as f:
        payload = pickle.load(f)
    if payload.get("version") != CHECKPOINT_VERSION:
        raise ValueError(f"unsupported checkpoint version: {payload.get('version')}")

    random.setstate(payload["random_state"])
    np.random.set_state(payload["np_random_state"])

    sim = payload["simulation"]
    sim.recorder = None
    sim._started = True
    sim._finished = False
    return sim, int(payload["tick"])


def fingerprint(simulation) -> dict:
    """Deterministic public-ish fingerprint for recovery tests (not an API payload)."""
    trades = simulation.exchange.trade_history
    return {
        "tick": simulation.current_tick,
        "trade_count": len(trades),
        "trade_prices": [float(t.price) for t in trades],
        "trade_qtys": [int(t.quantity) for t in trades],
        "trade_symbols": [t.symbol for t in trades],
        "cash": round(sum(t.money for t in simulation.traders), 6),
        "shares": int(sum(t.shares for t in simulation.traders)),
        "fees": round(simulation.total_fees, 6),
        "next_news": simulation.next_news_event,
        "next_social": simulation.next_social_event,
        "queue_len": len(simulation.event_queue),
    }
