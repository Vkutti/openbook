"""CLI entry for the live exchange worker process.

  python -m engine.worker --seed 42
"""

from __future__ import annotations

import argparse
import signal
import sys

from exchange.exchange import Exchange
from engine.live_engine import LiveEngine
from engine.universe import build_demo_universe
from simulation.clock import RealClock


def main(argv=None):
    parser = argparse.ArgumentParser(description="Live ASE exchange worker")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--min-act", type=float, default=0.1)
    parser.add_argument("--max-act", type=float, default=2.0)
    parser.add_argument(
        "--session",
        choices=("always_open", "nyse"),
        default="always_open",
        help="always_open for demo 24/7; nyse for America/New_York calendar",
    )
    parser.add_argument(
        "--step-ms",
        type=float,
        default=50,
        help="Engine poll interval in milliseconds",
    )
    args = parser.parse_args(argv)

    companies, traders = build_demo_universe(args.seed)
    engine = LiveEngine(
        Exchange(),
        traders,
        companies,
        clock=RealClock(),
        min_act_sec=args.min_act,
        max_act_sec=args.max_act,
        seed=args.seed,
        session_mode=args.session,
    )

    running = True

    def _stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    print(
        f"Live worker started seed={args.seed} session={args.session} "
        f"phase={engine.phase.value}",
        flush=True,
    )
    step = max(0.01, args.step_ms / 1000.0)
    while running:
        phase = engine.step()
        if engine.seq % 40 == 0:
            snap = engine.snapshot("ABC")
            print(
                f"{snap['now']} phase={phase.value} "
                f"bid={snap['best_bid']} ask={snap['best_ask']} "
                f"trades={snap['trade_count']}",
                flush=True,
            )
        engine.clock.sleep(step)

    print("Live worker stopped.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
