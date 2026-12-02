"""Background thread: full Simulation + LiveRunner writing per-day logs.

Started by the API process when ASE_LIVE=1, or via ``python -m engine.live_worker``.
Does not serve HTTP.
"""

from __future__ import annotations

import os
import signal
import threading
from datetime import datetime

from company.economy import Economy
from exchange.exchange import Exchange
from engine.live_runner import LiveRunner
from main import build_companies, build_traders, seed_everything
from simulation.clock import RealClock
from simulation.live_recorder import live_root
from simulation.simulation import Simulation


class LiveWorker:
    def __init__(
        self,
        session_mode: str = "nyse",
        time_scale: float = 1.0,
        runs_dir=None,
        step_ms: float = 100,
        seed=None,
        production: bool = False,
    ):
        self.session_mode = session_mode
        self.time_scale = time_scale
        self.runs_dir = runs_dir
        self.step_ms = step_ms
        self.seed = seed  # None for live (unseeded)
        self.production = production
        self.runner: LiveRunner | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _build(self):
        # Live is unseeded: draw entropy once; never publish the value.
        if self.seed is None:
            import random

            # NumPy MT19937 legacy seeding is uint32-only
            entropy = random.SystemRandom().getrandbits(32)
            seed_everything(entropy)
            # Intentionally discard entropy reference — not stored on recorder
        else:
            # Dev/test only
            seed_everything(self.seed)

        companies = build_companies()
        traders = build_traders(list(companies.keys()))
        sim = Simulation(
            Exchange(),
            traders,
            companies=companies,
            days=1,
            economy=Economy(0.05),
            enable_session_prints=True,
            enable_circuit_breakers=True,
            seed=None,  # public-facing seed stays null
            live_mode=True,
        )
        self.runner = LiveRunner(
            sim,
            clock=RealClock(),
            session_mode=self.session_mode,
            time_scale=self.time_scale,
            production=self.production,
            runs_dir=self.runs_dir,
            auto_record=True,
        )

    def start(self):
        if self.running:
            return
        self._stop.clear()

        def _loop():
            import logging

            log = logging.getLogger("ase-worker")
            try:
                self._build()
            except Exception:
                log.exception("live worker build failed")
                return
            interval = max(0.05, self.step_ms / 1000.0)
            while not self._stop.is_set():
                try:
                    self.runner.poll()
                except Exception:
                    log.exception("live worker poll failed")
                self._stop.wait(interval)

        self._thread = threading.Thread(target=_loop, name="ase-live-worker", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        if self.runner is not None:
            try:
                self.runner.close()
            except Exception:
                pass

    def status(self) -> dict:
        if self.runner is None:
            return {
                "ok": False,
                "running": self.running,
                "booting": self.running,
            }
        s = self.runner.status
        if s is None:
            return {
                "ok": False,
                "running": self.running,
                "booting": True,
                "session_mode": self.session_mode,
                "time_scale": self.time_scale,
            }
        return {
            "ok": True,
            "running": self.running,
            "phase": s.phase,
            "session_mode": s.session_mode,
            "trading_date": s.trading_date,
            "current_tick": s.current_tick,
            "target_tick": s.target_tick,
            "next_open": s.next_open,
            "catching_up": s.catching_up,
            "time_scale": s.time_scale,
            "now": s.now,
            "seed": None,
        }


WORKER = LiveWorker()


def main(argv=None):
    import argparse
    import sys
    from pathlib import Path

    from api.logging_setup import configure_logging
    from api.settings import env_bool, runs_dir

    configure_logging("ase-worker")

    parser = argparse.ArgumentParser(description="ASE live market worker")
    parser.add_argument(
        "--session",
        choices=("nyse", "always_open"),
        default=os.environ.get("ASE_SESSION", "nyse"),
    )
    parser.add_argument("--time-scale", type=float, default=1.0)
    parser.add_argument("--step-ms", type=float, default=100)
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="DEV ONLY — omit in production (live is unseeded)",
    )
    parser.add_argument("--production", action="store_true")
    args = parser.parse_args(argv)

    production = args.production or env_bool("ASE_PRODUCTION", False)
    if production and abs(args.time_scale - 1.0) > 1e-9:
        raise SystemExit("ASE_TIME_SCALE must be 1.0 when ASE_PRODUCTION=1")

    root = runs_dir()
    Path(root).mkdir(parents=True, exist_ok=True)

    worker = LiveWorker(
        session_mode=args.session,
        time_scale=args.time_scale,
        step_ms=args.step_ms,
        seed=args.seed,
        production=production,
        runs_dir=root,
    )
    worker.start()
    print(
        f"Live worker up session={args.session} scale={args.time_scale} "
        f"live_dir={live_root(root)} runs_dir={root}",
        flush=True,
    )

    def _stop(*_):
        worker.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    while worker.running:
        threading.Event().wait(1.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
