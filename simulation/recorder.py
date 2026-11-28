"""Sim-tick event recorder: JSONL under runs/<run_id>/."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path


DEFAULT_RUNS_DIR = Path(__file__).resolve().parents[1] / "runs"


def _json_default(obj):
    if isinstance(obj, uuid.UUID):
        return str(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


class RunRecorder:
    def __init__(
        self,
        seed=None,
        days=None,
        symbols=None,
        runs_dir=None,
        run_id=None,
        trader_types=None,
    ):
        self.runs_dir = Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR
        self.run_id = run_id or time.strftime("%Y%m%d_%H%M%S") + f"_s{seed}"
        self.run_dir = self.runs_dir / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)

        self.events_path = self.run_dir / "events.jsonl"
        self.meta_path = self.run_dir / "meta.json"
        self.index_path = self.run_dir / "ticks.idx"

        self._fh = open(self.events_path, "w", encoding="utf-8")
        self._offset = 0
        self._tick_offsets = {}
        self._event_count = 0
        self._min_tick = None
        self._max_tick = None

        self.meta = {
            "run_id": self.run_id,
            "seed": seed,
            "days": days,
            "symbols": list(symbols or []),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "trader_types": {str(k): v for k, v in (trader_types or {}).items()},
            "schema_version": 1,
        }
        self._write_meta()

    def _write_meta(self):
        tmp = dict(self.meta)
        tmp["event_count"] = self._event_count
        tmp["min_tick"] = self._min_tick
        tmp["max_tick"] = self._max_tick
        with open(self.meta_path, "w", encoding="utf-8") as f:
            json.dump(tmp, f, indent=2, default=_json_default)

    def emit(self, event_type, tick, **payload):
        record = {"type": event_type, "tick": int(tick), **payload}
        line = json.dumps(record, separators=(",", ":"), default=_json_default) + "\n"
        if tick not in self._tick_offsets:
            self._tick_offsets[tick] = self._offset
        self._fh.write(line)
        self._offset += len(line.encode("utf-8"))
        self._event_count += 1
        if self._min_tick is None or tick < self._min_tick:
            self._min_tick = tick
        if self._max_tick is None or tick > self._max_tick:
            self._max_tick = tick

    def record_trade(self, trade, buy_type=None, sell_type=None):
        self.emit(
            "trade",
            trade.tick,
            symbol=trade.symbol,
            price=trade.price,
            quantity=trade.quantity,
            buy_trader_id=str(trade.buy_trader_id),
            sell_trader_id=str(trade.sell_trader_id),
            buy_type=buy_type,
            sell_type=sell_type,
        )

    def record_bbo(self, tick, symbol, state):
        mid = None
        if state.best_bid is not None and state.best_ask is not None:
            mid = 0.5 * (state.best_bid + state.best_ask)
        self.emit(
            "bbo",
            tick,
            symbol=symbol,
            best_bid=state.best_bid,
            best_ask=state.best_ask,
            mid=mid,
            last=state.last_trade_price,
            spread=state.spread,
            volume=state.volume,
            bid_depth=list(state.bid_depth or []),
            ask_depth=list(state.ask_depth or []),
            halted=bool(state.halted),
            session_phase=state.session_phase,
            liquidity_stress=state.liquidity_stress,
            imbalance=state.imbalance,
            sentiment=state.sentiment_value,
            flow_multiplier=state.flow_multiplier,
            risk_free_rate=state.risk_free_rate,
            time_label=state.time_label,
            sector=state.sector,
        )

    def record_auction(self, tick, symbol, phase, price, volume=0):
        self.emit(
            "auction",
            tick,
            symbol=symbol,
            phase=phase,
            price=price,
            volume=volume,
        )

    def record_halt(self, tick, symbol, until_tick, price=None):
        self.emit(
            "halt",
            tick,
            symbol=symbol,
            until_tick=until_tick,
            price=price,
        )

    def record_headline(self, event):
        self.emit(
            "headline",
            event.tick,
            kind=event.kind,
            source=event.source,
            headline=event.headline,
            symbol=getattr(event, "symbol", None),
            sector=getattr(event, "sector", None),
            sign=event.sign,
            intensity=event.intensity,
        )

    def finalize(self, extra_meta=None):
        self._fh.flush()
        self._fh.close()
        with open(self.index_path, "w", encoding="utf-8") as f:
            json.dump({str(k): v for k, v in sorted(self._tick_offsets.items())}, f)
        if extra_meta:
            self.meta.update(extra_meta)
        self._write_meta()
        return str(self.run_dir)

    def close(self):
        if not self._fh.closed:
            self.finalize()
