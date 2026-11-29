"""In-process live market hub — engine + public feed for the API.

v1 co-locates the worker thread with FastAPI. Matching still never runs
inside a request handler; requests only read published snapshots.
"""

from __future__ import annotations

import os
import queue
import threading
from collections import deque
from typing import Optional

from exchange.exchange import Exchange
from engine.live_engine import LiveEngine
from engine.universe import build_demo_universe
from simulation.clock import Clock, RealClock


class LiveHub:
    def __init__(self):
        self.engine: Optional[LiveEngine] = None
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._subscribers: list[queue.Queue] = []
        self._series: dict[str, deque] = {}
        self._latest: Optional[dict] = None
        self.seed = 42
        self.step_ms = 50

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def bootstrap(
        self,
        seed: int = 42,
        clock: Clock | None = None,
        session_mode: str | None = None,
        min_act_sec: float = 0.15,
        max_act_sec: float = 1.5,
        step_ms: int = 50,
    ):
        session_mode = session_mode or os.environ.get("ASE_SESSION", "always_open")
        companies, traders = build_demo_universe(seed)
        engine = LiveEngine(
            Exchange(),
            traders,
            companies,
            clock=clock or RealClock(),
            min_act_sec=min_act_sec,
            max_act_sec=max_act_sec,
            seed=seed,
            session_mode=session_mode,
        )
        with self._lock:
            self.engine = engine
            self.seed = seed
            self.step_ms = step_ms
            self._series = {s: deque(maxlen=3600) for s in companies}
            self._publish_locked()
        return self

    def _publish_locked(self):
        if self.engine is None:
            return
        view = self.engine.public_view()
        for sym, book in view["books"].items():
            series = self._series.setdefault(sym, deque(maxlen=3600))
            series.append(
                {
                    "tick": view["tick"],
                    "ts": view["now"],
                    "mid": book.get("mid"),
                    "last": book.get("last"),
                    "best_bid": book.get("best_bid"),
                    "best_ask": book.get("best_ask"),
                    "spread": book.get("spread"),
                }
            )
        self._latest = view
        dead = []
        for q in self._subscribers:
            try:
                q.put_nowait({"type": "snapshot", "snapshot": view})
            except queue.Full:
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    q.put_nowait({"type": "snapshot", "snapshot": view})
                except queue.Full:
                    dead.append(q)
        for q in dead:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def step_once(self) -> dict:
        with self._lock:
            if self.engine is None:
                raise RuntimeError("hub not bootstrapped")
            self.engine.step()
            self._publish_locked()
            return self._latest

    def run_steps(self, n: int, step_sec: float = 0.05):
        for _ in range(n):
            self.step_once()
            with self._lock:
                self.engine.clock.sleep(step_sec)

    def start(self):
        if self.running:
            return
        if self.engine is None:
            self.bootstrap()
        self._stop.clear()

        def _loop():
            interval = max(0.01, self.step_ms / 1000.0)
            while not self._stop.is_set():
                try:
                    self.step_once()
                except Exception as exc:  # noqa: BLE001 — keep worker alive
                    print(f"[live-hub] step error: {exc}", flush=True)
                self._stop.wait(interval)

        self._thread = threading.Thread(target=_loop, name="ase-live-hub", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def subscribe(self, maxsize: int = 8) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=maxsize)
        with self._lock:
            self._subscribers.append(q)
            if self._latest is not None:
                try:
                    q.put_nowait({"type": "snapshot", "snapshot": self._latest})
                except queue.Full:
                    pass
        return q

    def unsubscribe(self, q: queue.Queue):
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def status(self) -> dict:
        with self._lock:
            if self.engine is None:
                return {"ok": False, "running": False}
            return {
                "ok": True,
                "running": self.running,
                "seed": self.seed,
                "seq": self.engine.seq,
                "phase": self.engine.phase.value,
                "session_mode": self.engine.session.mode,
                "symbols": list(self.engine.companies.keys()),
                "trade_count": len(self.engine.trade_log),
                "now": self.engine.clock.now().isoformat(),
            }

    def snapshot(self) -> dict:
        with self._lock:
            if self._latest is None:
                raise RuntimeError("no snapshot yet")
            return self._latest

    def series_for(self, symbol: str) -> dict:
        symbol = symbol.upper()
        with self._lock:
            if symbol not in self._series:
                raise KeyError(symbol)
            points = list(self._series[symbol])
            return {
                "symbol": symbol,
                "points": points,
                "auctions": [],
                "halts": [],
            }


# Process-wide hub used by the API
HUB = LiveHub()
