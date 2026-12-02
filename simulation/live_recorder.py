"""Per-trading-day live event log.

Append mode, flush per tick, incremental tick index.
Live metadata always has ``seed: null`` (unseeded market).
Same event schema as batch ``RunRecorder`` plus book / session / day_summary.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import date, datetime
from pathlib import Path

from simulation.recorder import DEFAULT_RUNS_DIR, _json_default


LIVE_SUBDIR = "live"


def live_root(runs_dir=None) -> Path:
    root = Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR
    return root / LIVE_SUBDIR


def day_run_id(trading_date: date | str) -> str:
    if isinstance(trading_date, datetime):
        trading_date = trading_date.date()
    if isinstance(trading_date, date):
        trading_date = trading_date.isoformat()
    return str(trading_date)


class LiveDayRecorder:
    """Duck-compatible with Simulation.recorder + live-only event types."""

    def __init__(
        self,
        trading_date: date | str,
        symbols=None,
        runs_dir=None,
        session_mode: str = "nyse",
        trader_types=None,
        trader_count: int | None = None,
    ):
        self.runs_dir = Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR
        self.live_dir = live_root(self.runs_dir)
        self.live_dir.mkdir(parents=True, exist_ok=True)

        self.trading_date = (
            trading_date.isoformat()
            if isinstance(trading_date, (date, datetime))
            else str(trading_date)
        )
        self.run_id = day_run_id(self.trading_date)
        self.run_dir = self.live_dir / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)

        self.events_path = self.run_dir / "events.jsonl"
        self.meta_path = self.run_dir / "meta.json"
        self.index_path = self.run_dir / "ticks.idx"

        self._tick_offsets = {}
        self._event_count = 0
        self._min_tick = None
        self._max_tick = None
        self._last_book_wall = {}  # symbol -> monotonic time
        # 1s was fine locally; on Railway free tier it ballooned events.jsonl to 100MB+.
        self._book_interval_sec = float(os.environ.get("ASE_BOOK_INTERVAL_SEC", "2.0"))
        self._closed = False

        append = self.events_path.is_file() and self.events_path.stat().st_size > 0
        if append:
            self._recover_state()
            self._fh = open(self.events_path, "a", encoding="utf-8")
            self._offset = self.events_path.stat().st_size
        else:
            self._fh = open(self.events_path, "w", encoding="utf-8")
            self._offset = 0

        self.meta = {
            "run_id": self.run_id,
            "seed": None,  # live is unseeded — never populate
            "mode": "live",
            "trading_date": self.trading_date,
            "session_mode": session_mode,
            "days": 1,
            "symbols": list(symbols or []),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "trader_types": {str(k): v for k, v in (trader_types or {}).items()},
            "schema_version": 2,
        }
        types = self.meta["trader_types"]
        if trader_count is not None:
            self.meta["trader_count"] = int(trader_count)
        elif types and all(isinstance(v, int) for v in types.values()):
            self.meta["trader_count"] = int(sum(types.values()))
        else:
            self.meta["trader_count"] = len(types)
        # Preserve created_at if resuming
        if append and self.meta_path.is_file():
            with open(self.meta_path, encoding="utf-8") as f:
                prev = json.load(f)
            self.meta["created_at"] = prev.get("created_at", self.meta["created_at"])
            if prev.get("symbols") and not self.meta["symbols"]:
                self.meta["symbols"] = prev["symbols"]
        self.meta["seed"] = None
        self._write_meta()
        self._write_current_pointer()

    def _recover_state(self):
        if self.index_path.is_file():
            with open(self.index_path, encoding="utf-8") as f:
                raw = json.load(f)
            self._tick_offsets = {int(k): int(v) for k, v in raw.items()}
        if self.meta_path.is_file():
            with open(self.meta_path, encoding="utf-8") as f:
                prev = json.load(f)
            self._event_count = int(prev.get("event_count") or 0)
            self._min_tick = prev.get("min_tick")
            self._max_tick = prev.get("max_tick")

    def _write_current_pointer(self):
        pointer = self.live_dir / "current.json"
        with open(pointer, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "trading_date": self.trading_date,
                    "run_id": self.run_id,
                    "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                },
                f,
            )

    def _write_meta(self):
        tmp = dict(self.meta)
        tmp["seed"] = None
        tmp["event_count"] = self._event_count
        tmp["min_tick"] = self._min_tick
        tmp["max_tick"] = self._max_tick
        with open(self.meta_path, "w", encoding="utf-8") as f:
            json.dump(tmp, f, indent=2, default=_json_default)

    def _write_index(self):
        with open(self.index_path, "w", encoding="utf-8") as f:
            json.dump(
                {str(k): v for k, v in sorted(self._tick_offsets.items())},
                f,
                separators=(",", ":"),
            )

    def _ensure_open(self):
        if self._closed:
            raise RuntimeError("recorder already finalized")
        if self._fh is None or self._fh.closed:
            self._fh = open(self.events_path, "a", encoding="utf-8")
            self._offset = self.events_path.stat().st_size

    def emit(self, event_type, tick, **payload):
        self._ensure_open()
        # Hard guard: never write a seed field into events
        payload.pop("seed", None)
        payload.pop("fundamental_value", None)
        payload.pop("fundamental_price", None)
        payload.pop("magnitude", None)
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

    def soft_flush(self):
        """Cheap buffer flush for second-by-second live publishing."""
        self._ensure_open()
        self._fh.flush()

    def flush_tick(self):
        """Flush OS buffers and refresh incremental index + meta (call ~1/sec live)."""
        self._ensure_open()
        self._fh.flush()
        try:
            os.fsync(self._fh.fileno())
        except OSError:
            pass
        self._write_index()
        self._write_meta()

    # --- same surface as RunRecorder ---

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
        # Live samples use the shared bbo shape (replay-compatible)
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

    def record_book(self, tick, symbol, state, force=False, live_seq=None):
        """Throttled depth snapshot (~1/sec wall per symbol)."""
        now = time.monotonic()
        last = self._last_book_wall.get(symbol, 0.0)
        if not force and (now - last) < self._book_interval_sec:
            return False
        self._last_book_wall[symbol] = now
        mid = None
        if state.best_bid is not None and state.best_ask is not None:
            mid = 0.5 * (state.best_bid + state.best_ask)
        payload = dict(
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
            time_label=state.time_label,
            sector=state.sector,
            wall_ts=time.time(),
        )
        if live_seq is not None:
            payload["live_seq"] = int(live_seq)
        self.emit("book", tick, **payload)
        return True

    def record_session(self, tick, phase, status=None, **extra):
        self.emit(
            "session",
            tick,
            phase=phase,
            status=status or phase,
            trading_date=self.trading_date,
            **extra,
        )

    def record_day_summary(self, tick, summary: dict):
        clean = {k: v for k, v in summary.items() if k not in ("seed", "magnitude")}
        self.emit("day_summary", tick, **clean)

    def record_portfolio(self, tick, desk: dict):
        """Public desk aggregate snapshot (no wallets / FV / seeds)."""
        payload = {
            "trading_date": self.trading_date,
            "equity": desk.get("equity"),
            "holdings_by_symbol": desk.get("holdings_by_symbol") or [],
            "by_strategy": desk.get("by_strategy") or [],
            "sector_breakdown": desk.get("sector_breakdown") or [],
            "lifecycle_today": desk.get("lifecycle_today"),
        }
        self.emit("portfolio", tick, **payload)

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

    def truncate_to_tick(self, max_tick: int):
        """Keep only events with ``tick <= max_tick``; rebuild index and reopen append.

        Used after checkpoint restore so the log does not contain post-checkpoint
        events from a crashed process.
        """
        max_tick = int(max_tick)
        if self._closed:
            raise RuntimeError("cannot truncate a finalized recorder")

        self._fh.flush()
        self._fh.close()

        kept = []
        if self.events_path.is_file():
            with open(self.events_path, encoding="utf-8") as f:
                for line in f:
                    raw = line.strip()
                    if not raw:
                        continue
                    try:
                        event = json.loads(raw)
                    except json.JSONDecodeError:
                        # Truncated trailing line from an abrupt container stop
                        continue
                    try:
                        if int(event["tick"]) <= max_tick:
                            kept.append(raw + "\n")
                    except (KeyError, TypeError, ValueError):
                        continue

        tmp = self.events_path.with_suffix(".jsonl.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(kept)
        tmp.replace(self.events_path)

        self._tick_offsets = {}
        self._event_count = 0
        self._min_tick = None
        self._max_tick = None
        self._offset = 0
        for line in kept:
            try:
                event = json.loads(line)
                tick = int(event["tick"])
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                continue
            if tick not in self._tick_offsets:
                self._tick_offsets[tick] = self._offset
            self._offset += len(line.encode("utf-8"))
            self._event_count += 1
            if self._min_tick is None or tick < self._min_tick:
                self._min_tick = tick
            if self._max_tick is None or tick > self._max_tick:
                self._max_tick = tick

        self._fh = open(self.events_path, "a", encoding="utf-8")
        self._write_index()
        self._write_meta()
        return self._event_count

    def finalize(self, extra_meta=None):
        if self._closed:
            return str(self.run_dir)
        self.flush_tick()
        if extra_meta:
            safe = {k: v for k, v in extra_meta.items() if k != "seed"}
            self.meta.update(safe)
        self.meta["seed"] = None
        self.meta["finalized_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self._write_meta()
        self._fh.close()
        self._closed = True
        return str(self.run_dir)

    def abandon(self):
        """Close the file handle without finalize (crash / process exit simulation)."""
        if not self._closed and not self._fh.closed:
            self._fh.flush()
            self._fh.close()

    def close(self):
        if not self._closed:
            self.finalize()
