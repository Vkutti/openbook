"""Load recorded runs, tick index, and reconstruct snapshots."""

from __future__ import annotations

import json
from pathlib import Path

from simulation.recorder import DEFAULT_RUNS_DIR


def list_runs(runs_dir=None):
    root = Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR
    if not root.exists():
        return []
    out = []
    for path in sorted(root.iterdir()):
        meta_path = path / "meta.json"
        if not meta_path.is_file():
            continue
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        meta["path"] = str(path)
        out.append(meta)
    return out


def load_meta(run_id, runs_dir=None):
    root = Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR
    meta_path = root / run_id / "meta.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"run not found: {run_id}")
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    meta["path"] = str(root / run_id)
    return meta


def load_tick_index(run_id, runs_dir=None):
    root = Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR
    idx_path = root / run_id / "ticks.idx"
    if not idx_path.is_file():
        return {}
    with open(idx_path, encoding="utf-8") as f:
        raw = json.load(f)
    return {int(k): int(v) for k, v in raw.items()}


def iter_events(run_id, runs_dir=None, from_tick=None, to_tick=None):
    root = Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR
    events_path = root / run_id / "events.jsonl"
    if not events_path.is_file():
        raise FileNotFoundError(f"events not found for run: {run_id}")

    index = load_tick_index(run_id, runs_dir=runs_dir)
    start_offset = 0
    if from_tick is not None and index:
        eligible = [off for tick, off in index.items() if tick >= from_tick]
        if eligible:
            start_offset = min(eligible)
        elif from_tick > max(index):
            return

    with open(events_path, encoding="utf-8") as f:
        if start_offset:
            f.seek(start_offset)
        for line in f:
            raw = line.strip()
            if not raw:
                continue
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                # Tolerate truncated/corrupt trailing lines from abrupt worker stops
                continue
            tick = event["tick"]
            if from_tick is not None and tick < from_tick:
                continue
            if to_tick is not None and tick > to_tick:
                break
            yield event


def snapshot_at(run_id, tick, runs_dir=None, tape_limit=50, headline_limit=20):
    """Reconstruct public market view at sim tick t (inclusive)."""
    meta = load_meta(run_id, runs_dir=runs_dir)
    symbols = meta.get("symbols") or []

    books = {
        s: {
            "best_bid": None,
            "best_ask": None,
            "mid": None,
            "last": None,
            "spread": None,
            "volume": 0,
            "bid_depth": [],
            "ask_depth": [],
            "halted": False,
            "session_phase": "continuous",
            "liquidity_stress": 1.0,
            "imbalance": 0.0,
            "sentiment": 0.0,
            "sector": None,
            "time_label": None,
        }
        for s in symbols
    }
    flow_multiplier = 1.0
    risk_free_rate = None
    tape = []
    headlines = []
    auctions = []
    halts = {}
    last_tick_seen = None

    for event in iter_events(run_id, runs_dir=runs_dir, to_tick=tick):
        last_tick_seen = event["tick"]
        et = event["type"]
        if et in ("bbo", "book"):
            sym = event["symbol"]
            if sym not in books:
                books[sym] = {}
            books[sym].update(
                {
                    "best_bid": event.get("best_bid"),
                    "best_ask": event.get("best_ask"),
                    "mid": event.get("mid"),
                    "last": event.get("last"),
                    "spread": event.get("spread"),
                    "volume": event.get("volume"),
                    "bid_depth": event.get("bid_depth") or [],
                    "ask_depth": event.get("ask_depth") or [],
                    "halted": event.get("halted", False),
                    "session_phase": event.get("session_phase", "continuous"),
                    "liquidity_stress": event.get("liquidity_stress", 1.0),
                    "imbalance": event.get("imbalance", 0.0),
                    "sentiment": event.get("sentiment", 0.0),
                    "sector": event.get("sector"),
                    "time_label": event.get("time_label"),
                    "live_seq": event.get("live_seq"),
                    "wall_ts": event.get("wall_ts"),
                }
            )
            if event.get("flow_multiplier") is not None:
                flow_multiplier = event["flow_multiplier"]
            if event.get("risk_free_rate") is not None:
                risk_free_rate = event["risk_free_rate"]
        elif et == "session":
            # Apply phase to all books when no per-symbol override
            for sym in books:
                books[sym]["session_phase"] = event.get("phase") or books[sym].get(
                    "session_phase"
                )
        elif et == "day_summary":
            pass  # available via dedicated endpoint; not part of book view
        elif et == "trade":
            tape.append(
                {
                    "tick": event["tick"],
                    "symbol": event.get("symbol"),
                    "price": event["price"],
                    "quantity": event["quantity"],
                    "buy_type": event.get("buy_type"),
                    "sell_type": event.get("sell_type"),
                }
            )
        elif et == "headline":
            headlines.append(
                {
                    "tick": event["tick"],
                    "kind": event.get("kind"),
                    "source": event.get("source"),
                    "headline": event.get("headline"),
                    "symbol": event.get("symbol"),
                    "sector": event.get("sector"),
                    "sign": event.get("sign"),
                    "intensity": event.get("intensity"),
                }
            )
        elif et == "auction":
            auctions.append(
                {
                    "tick": event["tick"],
                    "symbol": event.get("symbol"),
                    "phase": event.get("phase"),
                    "price": event.get("price"),
                    "volume": event.get("volume", 0),
                }
            )
        elif et == "halt":
            halts[event["symbol"]] = {
                "tick": event["tick"],
                "until_tick": event.get("until_tick"),
                "price": event.get("price"),
            }

    for sym, info in halts.items():
        until = info.get("until_tick")
        if until is not None and tick < until and sym in books:
            books[sym]["halted"] = True

    # Observation contract: never expose raw magnitude / company / true FV
    for h in headlines:
        assert "magnitude" not in h
        assert "company" not in h

    return {
        "run_id": run_id,
        "tick": tick,
        "last_tick_seen": last_tick_seen,
        "symbols": list(books.keys()) or symbols,
        "books": books,
        "tape": tape[-tape_limit:],
        "headlines": headlines[-headline_limit:],
        "auctions": auctions,
        "halts": halts,
        "flow_multiplier": flow_multiplier,
        "risk_free_rate": risk_free_rate,
        "seed": meta.get("seed"),
        "days": meta.get("days"),
    }


def series_for_symbol(run_id, symbol, runs_dir=None, to_tick=None):
    """Public mid/last/bid/ask time series for charting (no FV / company)."""
    points = []
    auctions = []
    halts = []
    for event in iter_events(run_id, runs_dir=runs_dir, to_tick=to_tick):
        if event.get("symbol") != symbol and event["type"] in (
            "bbo",
            "book",
            "auction",
            "halt",
        ):
            continue
        et = event["type"]
        if et in ("bbo", "book") and event.get("symbol") == symbol:
            mid = event.get("mid")
            last = event.get("last")
            price = mid if mid is not None else last
            if price is None:
                continue
            points.append(
                {
                    "tick": event["tick"],
                    "mid": mid,
                    "last": last,
                    "best_bid": event.get("best_bid"),
                    "best_ask": event.get("best_ask"),
                    "time_label": event.get("time_label"),
                    "wall_ts": event.get("wall_ts"),
                    "live_seq": event.get("live_seq"),
                }
            )
        elif et == "auction" and event.get("symbol") == symbol:
            auctions.append(
                {
                    "tick": event["tick"],
                    "phase": event.get("phase"),
                    "price": event.get("price"),
                    "volume": event.get("volume", 0),
                }
            )
        elif et == "halt" and event.get("symbol") == symbol:
            halts.append(
                {
                    "tick": event["tick"],
                    "until_tick": event.get("until_tick"),
                    "price": event.get("price"),
                }
            )
    return {"symbol": symbol, "points": points, "auctions": auctions, "halts": halts}


def strategy_stats(run_id, runs_dir=None, to_tick=None):
    """Aggregate public strategy activity from trade events (no wallets)."""
    stats = {}
    for event in iter_events(run_id, runs_dir=runs_dir, to_tick=to_tick):
        if event["type"] != "trade":
            continue
        qty = int(event.get("quantity") or 0)
        notional = float(event.get("price") or 0) * qty
        for role, key in (("buy_type", "buys"), ("sell_type", "sells")):
            name = event.get(role) or "Unknown"
            bucket = stats.setdefault(
                name,
                {"type": name, "trades": 0, "buys": 0, "sells": 0, "volume": 0, "notional": 0.0},
            )
            bucket["trades"] += 1
            bucket[key] += 1
            bucket["volume"] += qty
            bucket["notional"] += notional
    rows = sorted(stats.values(), key=lambda r: r["trades"], reverse=True)
    return {"strategies": rows}
