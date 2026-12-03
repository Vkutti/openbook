"""TTL cache + single-pass live day views (snapshot, strategies, composite, series tips).

Avoids N× full JSONL scans on Overview / Terminal polls.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from typing import Any, Optional

from simulation.day_store import live_root
from simulation.run_store import iter_events, load_meta


_lock = threading.RLock()
_cache: dict[str, tuple[float, Any]] = {}
# Desk polls ~1Hz; longer TTL cuts repeat full-day JSONL walks within a sim minute.
DEFAULT_TTL_SEC = 2.5


def _get(key: str):
    with _lock:
        row = _cache.get(key)
        if row is None:
            return None
        expires, value = row
        if time.monotonic() > expires:
            _cache.pop(key, None)
            return None
        return value


def _set(key: str, value: Any, ttl: float = DEFAULT_TTL_SEC):
    with _lock:
        _cache[key] = (time.monotonic() + ttl, value)


def clear_live_cache():
    with _lock:
        _cache.clear()


def _empty_book():
    return {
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


def build_desk_bundle(
    run_id: str,
    tick: int,
    runs_dir=None,
    tape_limit: int = 50,
    headline_limit: int = 20,
    series_max_points: int = 400,
) -> dict[str, Any]:
    """One JSONL pass → snapshot books/tape + strategies + per-symbol series + composite."""
    root = live_root(runs_dir)
    meta = load_meta(run_id, runs_dir=root)
    symbols = meta.get("symbols") or []
    books = {s: _empty_book() for s in symbols}
    flow_multiplier = 1.0
    risk_free_rate = None
    tape = []
    headlines = []
    auctions = []
    halts = {}
    last_tick_seen = None
    strat_stats: dict[str, dict] = {}
    # symbol -> list of points (downsampled)
    series_points: dict[str, list] = defaultdict(list)
    series_auctions: dict[str, list] = defaultdict(list)
    series_halts: dict[str, list] = defaultdict(list)
    # for mover open reference
    first_mid: dict[str, float] = {}
    last_mid: dict[str, float] = {}

    def _note_strategy(name: str, key: str, qty: int, notional: float):
        if not name:
            name = "Unknown"
        bucket = strat_stats.setdefault(
            name,
            {"type": name, "trades": 0, "buys": 0, "sells": 0, "volume": 0, "notional": 0.0},
        )
        bucket["trades"] += 1
        bucket[key] += 1
        bucket["volume"] += qty
        bucket["notional"] += notional

    def _append_series(sym: str, event: dict):
        mid = event.get("mid")
        last = event.get("last")
        price = mid if mid is not None else last
        if price is None:
            return
        pt = {
            "tick": event["tick"],
            "mid": mid,
            "last": last,
            "best_bid": event.get("best_bid"),
            "best_ask": event.get("best_ask"),
            "time_label": event.get("time_label"),
            "wall_ts": event.get("wall_ts"),
            "live_seq": event.get("live_seq"),
        }
        pts = series_points[sym]
        # Keep last series_max_points; also replace same wall second
        wall = event.get("wall_ts")
        if wall is not None and pts:
            prev = pts[-1]
            if prev.get("wall_ts") is not None and int(prev["wall_ts"]) == int(wall):
                pts[-1] = pt
                last_mid[sym] = float(price)
                return
        pts.append(pt)
        if len(pts) > series_max_points:
            del pts[: len(pts) - series_max_points]
        if sym not in first_mid:
            first_mid[sym] = float(price)
        last_mid[sym] = float(price)

    for event in iter_events(run_id, runs_dir=root, to_tick=tick):
        last_tick_seen = event["tick"]
        et = event["type"]
        if et in ("bbo", "book"):
            sym = event.get("symbol")
            if not sym:
                continue
            if sym not in books:
                books[sym] = _empty_book()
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
            _append_series(sym, event)
        elif et == "session":
            for sym in books:
                books[sym]["session_phase"] = event.get("phase") or books[sym].get(
                    "session_phase"
                )
        elif et == "trade":
            qty = int(event.get("quantity") or 0)
            notional = float(event.get("price") or 0) * qty
            _note_strategy(event.get("buy_type"), "buys", qty, notional)
            _note_strategy(event.get("sell_type"), "sells", qty, notional)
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
            sym = event.get("symbol")
            if sym:
                series_auctions[sym].append(
                    {
                        "tick": event["tick"],
                        "phase": event.get("phase"),
                        "price": event.get("price"),
                        "volume": event.get("volume", 0),
                    }
                )
        elif et == "halt":
            sym = event.get("symbol")
            if sym:
                halts[sym] = {
                    "tick": event["tick"],
                    "until_tick": event.get("until_tick"),
                    "price": event.get("price"),
                }
                series_halts[sym].append(
                    {
                        "tick": event["tick"],
                        "until_tick": event.get("until_tick"),
                        "price": event.get("price"),
                    }
                )

    # Composite equal-weight mid by wall second / tick
    tick_map: dict[Any, dict] = {}
    for sym, pts in series_points.items():
        for p in pts:
            px = p.get("mid") if p.get("mid") is not None else p.get("last")
            if px is None:
                continue
            if p.get("wall_ts") is not None and float(p["wall_ts"]) > 1e9:
                key = int(float(p["wall_ts"]))
            elif p.get("live_seq") is not None:
                key = int(p["tick"]) * 1_000_000 + int(p["live_seq"])
            else:
                key = int(p["tick"])
            bucket = tick_map.get(key) or {"tick": key, "sum": 0.0, "n": 0}
            bucket["sum"] += float(px)
            bucket["n"] += 1
            tick_map[key] = bucket
    composite = [
        {"tick": b["tick"], "value": b["sum"] / b["n"]}
        for b in sorted(tick_map.values(), key=lambda x: x["tick"])
    ]

    movers = []
    for sym in symbols:
        book = books.get(sym) or {}
        last = book.get("mid")
        if last is None:
            last = book.get("last")
        if last is None:
            last = last_mid.get(sym)
        first = first_mid.get(sym)
        change = None
        abs_chg = None
        if first is not None and last is not None and first != 0:
            change = float(last) / float(first) - 1.0
            abs_chg = float(last) - float(first)
        movers.append(
            {
                "symbol": sym,
                "price": last,
                "open": first,
                "change": change,
                "abs": abs_chg,
                "volume": book.get("volume") or 0,
                "sector": book.get("sector"),
            }
        )

    strategies = sorted(strat_stats.values(), key=lambda r: r["trades"], reverse=True)
    snap = {
        "run_id": run_id,
        "seed": None,
        "mode": "live",
        "trading_date": run_id,
        "tick": last_tick_seen if last_tick_seen is not None else tick,
        "symbols": symbols,
        "books": books,
        "tape": tape[-tape_limit:],
        "headlines": headlines[-headline_limit:],
        "auctions": auctions,
        "halts": list(halts.values()),
        "flow_multiplier": flow_multiplier,
        "risk_free_rate": risk_free_rate,
        "strategies": strategies,
        "composite": composite[-series_max_points:],
        "movers": movers,
    }
    series_by_symbol = {
        sym: {
            "symbol": sym,
            "points": series_points.get(sym) or [],
            "auctions": series_auctions.get(sym) or [],
            "halts": series_halts.get(sym) or [],
        }
        for sym in symbols
    }
    return {"snapshot": snap, "series_by_symbol": series_by_symbol, "strategies": strategies}


def get_desk_bundle(
    run_id: str,
    tick: int,
    runs_dir=None,
    tape_limit: int = 50,
    headline_limit: int = 40,
) -> dict:
    key = f"desk:{run_id}:{tick}:{tape_limit}:{headline_limit}"
    hit = _get(key)
    if hit is not None:
        return hit
    bundle = build_desk_bundle(
        run_id,
        tick,
        runs_dir=runs_dir,
        tape_limit=tape_limit,
        headline_limit=headline_limit,
    )
    _set(key, bundle, ttl=DEFAULT_TTL_SEC)
    return bundle


def get_cached_series(run_id: str, symbol: str, tick: int, runs_dir=None) -> dict:
    bundle = get_desk_bundle(run_id, tick, runs_dir=runs_dir)
    ser = (bundle.get("series_by_symbol") or {}).get(symbol)
    if ser is not None:
        return ser
    # Fallback empty
    return {"symbol": symbol, "points": [], "auctions": [], "halts": []}
