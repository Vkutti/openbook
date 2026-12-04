#!/usr/bin/env python3
"""Start/stop the Fly Machine around NYSE regular trading hours.

Runs from GitHub Actions (or locally). Uses America/New_York so DST is correct.

Default window: start at 09:20, stop at 16:10 (Mon–Fri). Outside that window
the Machine should be stopped so Free-plan compute stays near zero overnight.

Env:
  FLY_APP                 default openbook-ase
  FLY_API_TOKEN           required for flyctl
  ASE_RTH_START           HH:MM (default 09:20)
  ASE_RTH_STOP            HH:MM (default 16:10)
  ASE_FLY_BUDGET_FORCE_STOP  if 1/true, always stop (anti-PAYG kill switch)
  DRY_RUN                 if 1, print action only
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from zoneinfo import ZoneInfo


APP = os.environ.get("FLY_APP", "openbook-ase")
TZ = ZoneInfo("America/New_York")


def _hhmm(name: str, default: str) -> tuple[int, int]:
    raw = (os.environ.get(name) or default).strip()
    hour, minute = raw.split(":", 1)
    return int(hour), int(minute)


def _env_bool(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def _fly(*args: str) -> str:
    cmd = ["flyctl", *args, "--app", APP]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr or proc.stdout or f"flyctl failed: {args}\n")
        raise SystemExit(proc.returncode or 1)
    return proc.stdout


def _machine_ids() -> list[str]:
    out = _fly("machine", "list", "--json")
    import json

    rows = json.loads(out or "[]")
    return [str(r["id"]) for r in rows if r.get("id")]


def _states() -> list[tuple[str, str]]:
    out = _fly("machine", "list", "--json")
    import json

    rows = json.loads(out or "[]")
    return [(str(r["id"]), str(r.get("state") or "")) for r in rows if r.get("id")]


def _in_rth(now: datetime) -> bool:
    if now.weekday() >= 5:  # Sat/Sun
        return False
    start_h, start_m = _hhmm("ASE_RTH_START", "09:20")
    stop_h, stop_m = _hhmm("ASE_RTH_STOP", "16:10")
    mins = now.hour * 60 + now.minute
    return (start_h * 60 + start_m) <= mins < (stop_h * 60 + stop_m)


def _ensure(desired: str) -> None:
    dry = _env_bool("DRY_RUN")
    for mid, state in _states():
        running = state in ("started", "starting", "replacing", "creating")
        if desired == "started" and not running:
            print(f"start {mid} (was {state})")
            if not dry:
                _fly("machine", "start", mid)
        elif desired == "stopped" and running:
            print(f"stop {mid} (was {state})")
            if not dry:
                _fly("machine", "stop", mid)
        else:
            print(f"ok {mid} state={state} desired={desired}")


def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    override = args[0] if args else "auto"
    if override not in ("auto", "start", "stop"):
        print("usage: fly_session_schedule.py [auto|start|stop]", file=sys.stderr)
        return 2

    now = datetime.now(TZ)
    force_stop = _env_bool("ASE_FLY_BUDGET_FORCE_STOP")
    ids = _machine_ids()
    if not ids:
        print(f"no machines for app={APP}", file=sys.stderr)
        return 1
    if len(ids) > 1:
        print(
            f"WARNING: {len(ids)} machines on {APP}; Free plan expects exactly 1",
            file=sys.stderr,
        )

    if force_stop and override != "start":
        print(f"{now.isoformat()} budget force-stop")
        _ensure("stopped")
        return 0

    if override == "start":
        want = "started"
    elif override == "stop":
        want = "stopped"
    else:
        want = "started" if _in_rth(now) else "stopped"

    print(
        f"{now.isoformat()} weekday={now.weekday()} rth={_in_rth(now)} "
        f"override={override} want={want}"
    )
    _ensure(want)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
