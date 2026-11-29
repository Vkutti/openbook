"""List and load live per-day runs under ``runs/live/<YYYY-MM-DD>/``."""

from __future__ import annotations

import json
from pathlib import Path

from simulation.live_recorder import day_run_id, live_root
from simulation.run_store import (
    iter_events,
    series_for_symbol,
    snapshot_at,
    strategy_stats,
)


def list_days(runs_dir=None):
    root = live_root(runs_dir)
    if not root.exists():
        return []
    out = []
    for path in sorted(root.iterdir()):
        if not path.is_dir():
            continue
        meta_path = path / "meta.json"
        if not meta_path.is_file():
            continue
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        meta["seed"] = None  # never expose
        meta.pop("path", None)
        out.append(meta)
    return out


def current_day_meta(runs_dir=None):
    root = live_root(runs_dir)
    pointer = root / "current.json"
    if not pointer.is_file():
        days = list_days(runs_dir)
        return days[-1] if days else None
    with open(pointer, encoding="utf-8") as f:
        ptr = json.load(f)
    run_id = ptr.get("run_id") or ptr.get("trading_date")
    if not run_id:
        return None
    try:
        meta = load_day(run_id, runs_dir=runs_dir)
    except FileNotFoundError:
        return None
    return meta


def load_day(trading_date, runs_dir=None):
    run_id = day_run_id(trading_date)
    root = live_root(runs_dir)
    meta_path = root / run_id / "meta.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"live day not found: {run_id}")
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    meta["seed"] = None
    meta["path"] = str(root / run_id)
    return meta


def day_events_path(trading_date, runs_dir=None) -> Path:
    run_id = day_run_id(trading_date)
    return live_root(runs_dir) / run_id / "events.jsonl"


def iter_day_events(trading_date, runs_dir=None, from_tick=None, to_tick=None):
    run_id = day_run_id(trading_date)
    # live days live under runs/live/; run_store expects runs_dir/run_id
    return iter_events(run_id, runs_dir=live_root(runs_dir), from_tick=from_tick, to_tick=to_tick)


def snapshot_day(trading_date, tick, runs_dir=None, tape_limit=50, headline_limit=20):
    run_id = day_run_id(trading_date)
    snap = snapshot_at(
        run_id,
        tick,
        runs_dir=live_root(runs_dir),
        tape_limit=tape_limit,
        headline_limit=headline_limit,
    )
    snap["seed"] = None
    snap["mode"] = "live"
    snap["trading_date"] = day_run_id(trading_date)
    return snap


def series_day(trading_date, symbol, runs_dir=None, to_tick=None):
    run_id = day_run_id(trading_date)
    out = series_for_symbol(
        run_id, symbol, runs_dir=live_root(runs_dir), to_tick=to_tick
    )
    return out


def strategies_day(trading_date, runs_dir=None, to_tick=None):
    run_id = day_run_id(trading_date)
    return strategy_stats(run_id, runs_dir=live_root(runs_dir), to_tick=to_tick)


def day_summary_event(trading_date, runs_dir=None):
    """Return the latest ``day_summary`` event for a live day, if any."""
    summary = None
    for event in iter_day_events(trading_date, runs_dir=runs_dir):
        if event.get("type") == "day_summary":
            summary = event
    if summary is None:
        raise FileNotFoundError(f"no day_summary for {day_run_id(trading_date)}")
    # Strip internal fields that must not leak
    out = {k: v for k, v in summary.items() if k not in ("seed", "magnitude")}
    out["seed"] = None
    return out
