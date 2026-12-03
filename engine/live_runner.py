"""Wall-clock pacer for the steppable Simulation.

Session modes (switchable):
  - ``nyse``: trade only 09:30–16:00 ET on NYSE trading days; catch up if late.
  - ``always_open``: map elapsed wall time → ticks (dev / portfolio demo).

``time_scale`` > 1 speeds the clock for local testing. Production config must
keep ``time_scale=1`` (enforced when ``production=True``).

The runner writes the live day log via ``LiveDayRecorder``. It never talks to
web clients — the API tails the file.
"""

from __future__ import annotations

import time as time_mod
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from simulation.calendar import (
    close_label_for_session_minute,
    next_open,
    phase_from_calendar,
    wall_to_session_minute,
)
from simulation.checkpoint import load_latest_checkpoint, save_checkpoint
from simulation.clock import Clock, MINUTES_PER_DAY, RealClock
from simulation.live_recorder import LiveDayRecorder
from simulation.session import EXCHANGE_TZ, SessionPhase
from simulation.simulation import Simulation


@dataclass
class RunnerStatus:
    phase: str
    session_mode: str
    now: str
    target_tick: Optional[int]
    current_tick: int
    session_minute: Optional[int]
    time_label: Optional[str]
    next_open: Optional[str]
    catching_up: bool
    time_scale: float
    trading_date: Optional[str] = None


class LiveRunner:
    def __init__(
        self,
        simulation: Simulation,
        clock: Clock | None = None,
        session_mode: str = "nyse",
        time_scale: float = 1.0,
        production: bool = False,
        day_base_tick: int = 0,
        runs_dir=None,
        recorder: LiveDayRecorder | None = None,
        auto_record: bool = True,
        checkpoint_every_minutes: int = 30,
        auto_restore: bool = True,
        pulse_traders: int = 48,
        full_book_every_sec: float = 5.0,
    ):
        if session_mode not in ("nyse", "always_open"):
            raise ValueError("session_mode must be 'nyse' or 'always_open'")
        time_scale = float(time_scale)
        if production and time_scale != 1.0:
            raise ValueError("time_scale must be 1.0 when production=True")
        if time_scale <= 0:
            raise ValueError("time_scale must be positive")

        self.simulation = simulation
        self.clock = clock or RealClock()
        self.session_mode = session_mode
        self.time_scale = time_scale
        self.production = production
        self.day_base_tick = int(day_base_tick)
        self.runs_dir = runs_dir
        self.auto_record = auto_record
        self.recorder = recorder
        # Large universes: checkpoint less often (pickle of 1k+ agents is expensive)
        self.checkpoint_every_minutes = max(1, int(checkpoint_every_minutes))
        self.auto_restore = auto_restore
        self.pulse_traders = max(8, int(pulse_traders))
        self.full_book_every_sec = max(1.0, float(full_book_every_sec))
        self._epoch: Optional[datetime] = None
        self._last_status: Optional[RunnerStatus] = None
        self._last_phase: Optional[SessionPhase] = None
        self._day_summary_written = False
        self._last_flushed_tick = -1
        self._last_checkpoint_tick = -1
        self._restored = False
        self._last_full_book_wall = 0.0
        self._last_meta_flush_wall = 0.0
        self._last_portfolio_wall = 0.0
        self.portfolio_every_sec = 5.0
        self._book_rotate_idx = 0
        # Paper Postgres drain must never block the desk; back off after failures.
        self._paper_backoff_until = 0.0
        self.paper_fail_backoff_sec = 5.0
        # After Railway sleep, skip long catch-up (keep desk live).
        # Default 30 sim minutes ≈ half hour wall at time_scale=1.
        self.max_always_open_catchup = 30
        # Never drain a large tick gap in one poll — protects the GIL /health.
        self.catchup_ticks_per_poll = 3
        # Full paper wallet rewrite at most this often (dirty traders sync sooner).
        self.paper_sync_every_sec = 5.0
        self._last_paper_sync_wall = 0.0

        self.simulation.live_mode = True
        if self.recorder is not None:
            self.simulation.recorder = self.recorder

    def _trading_date_str(self, now: datetime) -> str:
        return now.astimezone(EXCHANGE_TZ).date().isoformat()

    def _ensure_recorder(self, now: datetime):
        if not self.auto_record:
            return
        date_str = self._trading_date_str(now)
        if self.recorder is not None and self.recorder.trading_date == date_str:
            return
        if self.recorder is not None and not self.recorder._closed:
            self.recorder.finalize()
        # Slim public meta: counts only (not 1k UUID→type pairs)
        type_counts = {}
        for t in self.simulation.traders:
            name = type(t).__name__
            type_counts[name] = type_counts.get(name, 0) + 1
        self.recorder = LiveDayRecorder(
            trading_date=date_str,
            symbols=list(self.simulation.companies.keys()),
            runs_dir=self.runs_dir,
            session_mode=self.session_mode,
            trader_types=type_counts,
            trader_count=len(self.simulation.traders),
        )
        self.simulation.recorder = self.recorder
        self._day_summary_written = False
        # Attempt restore once per trading day after recorder is ready
        if self.auto_restore and not self._restored:
            self._try_restore_from_checkpoint()

    def _try_restore_from_checkpoint(self) -> bool:
        if self.recorder is None:
            return False
        loaded = load_latest_checkpoint(self.recorder.run_dir)
        if loaded is None:
            self._restored = True  # nothing to restore; don't retry forever
            return False
        try:
            sim, tick = loaded
            sim.live_mode = True
            sim.recorder = self.recorder
            # Checkpoint may carry batch-sparse next_* schedules — retarget for the desk.
            if hasattr(sim, "apply_live_event_cadence"):
                sim.apply_live_event_cadence()
            self.simulation = sim
            self.recorder.truncate_to_tick(tick)
            self._last_checkpoint_tick = tick
            self._last_flushed_tick = tick
            self._restored = True
            return True
        except Exception:
            import logging

            logging.getLogger("ase-worker").exception(
                "checkpoint restore failed; continuing without restore"
            )
            # Avoid retrying a corrupt log/checkpoint on every poll.
            self._restored = True
            # Ensure the recorder handle is open for append after a failed truncate.
            try:
                if self.recorder is not None and getattr(self.recorder, "_fh", None) is None:
                    self.recorder._fh = open(
                        self.recorder.events_path, "a", encoding="utf-8"
                    )
            except Exception:
                pass
            return False

    def _maybe_checkpoint(self, force: bool = False):
        if self.recorder is None:
            return None
        tick = self.simulation.current_tick
        if not force:
            if tick < 0:
                return None
            if self._last_checkpoint_tick >= 0:
                if tick - self._last_checkpoint_tick < self.checkpoint_every_minutes:
                    return None
            elif tick < self.checkpoint_every_minutes:
                return None
        path = save_checkpoint(self.simulation, self.recorder.run_dir, tick=tick)
        self._last_checkpoint_tick = tick
        return path

    def _ensure_started(self):
        if not self.simulation._started:
            self.simulation.start()
        if self._epoch is None:
            self._epoch = self.clock.now()

    def _ensure_horizon(self, target_tick: int):
        need_days = target_tick // MINUTES_PER_DAY + 1
        if need_days > self.simulation.days:
            self.simulation.set_horizon_days(need_days)

    def target_tick_at(self, now: datetime) -> tuple[Optional[int], Optional[int], SessionPhase]:
        """Return (absolute_tick, session_minute, phase)."""
        if self.session_mode == "always_open":
            self._ensure_started()
            elapsed_sec = (now - self._epoch).total_seconds() * self.time_scale
            session_minute = int(elapsed_sec // 60)
            abs_tick = self.day_base_tick + session_minute
            phase = SessionPhase.CONTINUOUS
            return abs_tick, session_minute % MINUTES_PER_DAY, phase

        phase = phase_from_calendar(now)
        sm = wall_to_session_minute(now)
        if sm is None:
            return None, None, phase
        abs_tick = self.day_base_tick + sm
        return abs_tick, sm, phase

    def _reanchor_always_open_epoch(self, now: datetime, current_tick: int):
        """Align wall-clock target with a restored (or otherwise ahead) sim tick.

        After checkpoint restore, ``current_tick`` can be far ahead of a fresh
        ``_epoch``. Without re-anchoring, ``poll`` waits until target catches up
        and the desk looks frozen.
        """
        if self.session_mode != "always_open":
            return
        minutes = max(0, int(current_tick) - self.day_base_tick)
        self._epoch = now - timedelta(seconds=(minutes * 60.0) / self.time_scale)

    def _emit_session_if_changed(self, phase: SessionPhase, tick: int):
        if self.recorder is None:
            return
        if self._last_phase == phase:
            return
        self.recorder.record_session(
            max(0, tick),
            phase.value,
            status=phase.value,
            time_label=close_label_for_session_minute(tick % MINUTES_PER_DAY)
            if tick >= 0
            else None,
        )
        self._last_phase = phase

    def _emit_books(self, tick: int, force: bool = False, symbols=None):
        if self.recorder is None:
            return
        if symbols is None:
            symbols = list(self.simulation.companies)
        live_seq = getattr(self.simulation, "live_seq", 0)
        for symbol in symbols:
            state = self.simulation.build_market_state(symbol)
            self.recorder.record_book(
                tick, symbol, state, force=force, live_seq=live_seq
            )

    def _publish_live_books(self, tick: int, dirty: set, force_all: bool = False):
        """1Hz dirty publishes + periodic full refresh (avoids 32× rebuild every poll)."""
        if self.recorder is None:
            return
        now = time_mod.monotonic()
        symbols = list(self.simulation.companies.keys())
        if force_all or (now - self._last_full_book_wall) >= self.full_book_every_sec:
            self._emit_books(tick, force=False, symbols=symbols)
            self._last_full_book_wall = now
            self.simulation.drain_dirty_symbols()
            return

        # Always refresh dirty names; rotate a few cold names so Overview stays warm
        rotate_n = min(4, len(symbols))
        cold = []
        if symbols:
            start = self._book_rotate_idx % len(symbols)
            for k in range(rotate_n):
                cold.append(symbols[(start + k) % len(symbols)])
            self._book_rotate_idx = (start + rotate_n) % len(symbols)
        publish = set(dirty) | set(cold)
        if publish:
            self._emit_books(tick, force=False, symbols=sorted(publish))
        self.simulation.drain_dirty_symbols()

    def _maybe_emit_portfolio(self, tick: int, force: bool = False):
        """Publish public desk MTM ~every few seconds for the API (separate-worker safe)."""
        if self.recorder is None:
            return
        now = time_mod.monotonic()
        if not force and (now - self._last_portfolio_wall) < self.portfolio_every_sec:
            return
        from simulation.portfolio_public import desk_aggregate

        desk = desk_aggregate(self.simulation)
        lifecycle = None
        if self.simulation.daily_summaries:
            lifecycle = self.simulation.daily_summaries[-1].get("lifecycle")
        desk["lifecycle_today"] = lifecycle
        self.recorder.record_portfolio(max(0, int(tick)), desk)
        self._last_portfolio_wall = now

    def _maybe_day_summary(self, phase: SessionPhase, tick: int):
        """Prefer Simulation._end_of_day summaries; only emit a stub if none yet."""
        if self.recorder is None or self._day_summary_written:
            return
        if phase not in (SessionPhase.CLOSING, SessionPhase.CLOSED):
            return
        if self.session_mode == "nyse" and phase == SessionPhase.CLOSED:
            if self.simulation.current_tick <= 0 and not self.simulation.exchange.trade_history:
                return
        elif phase != SessionPhase.CLOSING:
            return

        # Simulation already writes a full day_summary via the recorder
        if self.simulation.daily_summaries:
            self._day_summary_written = True
            return

        # Fallback stub (e.g. auctions disabled mid-catch-up)
        summary = {
            "trading_date": self.recorder.trading_date,
            "day": self.simulation.clock.day,
            "trade_count": len(self.simulation.exchange.trade_history),
            "total_fees": round(self.simulation.total_fees, 4),
            "strategies": [],
            "symbols": {},
        }
        self.recorder.record_day_summary(
            max(tick, self.simulation.current_tick), summary
        )
        self._day_summary_written = True

    def poll(self) -> RunnerStatus:
        """Advance the simulation to the wall-clock target tick (catch-up if behind)."""
        now = self.clock.now()
        if self._epoch is None:
            self._epoch = now
        # Recorder + optional checkpoint restore before start(), so RNG is not burned
        self._ensure_recorder(now)
        self._ensure_started()
        target, session_minute, phase = self.target_tick_at(now)

        # Checkpoint restore (or a prior catch-up) can leave sim ahead of wall target
        if (
            self.session_mode == "always_open"
            and target is not None
            and self.simulation.current_tick > target
        ):
            self._reanchor_always_open_epoch(now, self.simulation.current_tick)
            target, session_minute, phase = self.target_tick_at(now)

        catching_up = False
        prev_tick = self.simulation.current_tick
        # Free-tier sleep / long pause: wall clock jumps while the process is frozen.
        # Never replay hours of sim minutes — re-anchor and resume from current tick.
        max_catchup = int(getattr(self, "max_always_open_catchup", 30) or 30)
        if (
            self.session_mode == "always_open"
            and target is not None
            and target - self.simulation.current_tick > max_catchup
        ):
            self._reanchor_always_open_epoch(now, self.simulation.current_tick)
            target, session_minute, phase = self.target_tick_at(now)

        if target is not None:
            self._ensure_horizon(target)
            if self.simulation.current_tick < target:
                gap = target - self.simulation.current_tick
                catching_up = gap > 1
                budget = max(1, int(getattr(self, "catchup_ticks_per_poll", 3) or 3))
                self.simulation.advance_to(self.simulation.current_tick + min(gap, budget))

        tick_for_events = (
            target if target is not None else self.simulation.current_tick
        )
        self._emit_session_if_changed(phase, tick_for_events or 0)

        # Intra-minute pulse: keep tape/BBO moving every wall second while
        # sim minutes stay wall-clock aligned (Bloomberg-style live feed).
        dirty = set()
        if (
            target is not None
            and phase == SessionPhase.CONTINUOUS
            and not catching_up
        ):
            dirty = self.simulation.live_pulse(max_traders=self.pulse_traders)

        if target is not None and self.recorder is not None:
            if catching_up:
                self._emit_books(self.simulation.current_tick, force=True)
                self.simulation.drain_dirty_symbols()
            else:
                self._publish_live_books(
                    self.simulation.current_tick,
                    dirty,
                    force_all=(self.simulation.current_tick != prev_tick),
                )
            self._maybe_emit_portfolio(
                self.simulation.current_tick, force=catching_up
            )
            # Soft-flush every poll (tailer sees trades/books); meta/index ~1Hz.
            # Publish before paper/DB so a stuck pool cannot freeze the desk.
            self.recorder.soft_flush()
            now_mono = time_mod.monotonic()
            if (now_mono - self._last_meta_flush_wall) >= 1.0:
                self.recorder.flush_tick()
                self._last_meta_flush_wall = now_mono
            self._last_flushed_tick = self.simulation.current_tick
            if now_mono >= self._paper_backoff_until:
                try:
                    from simulation.paper_bridge import (
                        drain_inbound_orders,
                        sync_all_paper_traders,
                    )

                    applied = drain_inbound_orders(
                        self.simulation, runs_dir=self.runs_dir, max_orders=32
                    )
                    # Dirty traders sync immediately; force a full pass periodically
                    # so expiry/TTL refunds still land in Postgres.
                    sync_every = float(getattr(self, "paper_sync_every_sec", 5.0) or 5.0)
                    force = (
                        applied > 0
                        or catching_up
                        or (now_mono - self._last_paper_sync_wall) >= sync_every
                    )
                    sync_all_paper_traders(
                        self.simulation,
                        runs_dir=self.runs_dir,
                        force=force,
                    )
                    if force:
                        self._last_paper_sync_wall = now_mono
                except Exception:
                    import logging

                    self._paper_backoff_until = (
                        time_mod.monotonic() + self.paper_fail_backoff_sec
                    )
                    logging.getLogger("ase-worker").exception(
                        "paper drain/sync failed; backing off %.1fs",
                        self.paper_fail_backoff_sec,
                    )
            # Periodic intraday checkpoint (and after catch-up lands)
            self._maybe_checkpoint(force=catching_up and self.simulation.current_tick > 0)

        self._maybe_day_summary(phase, tick_for_events or 0)
        if phase in (SessionPhase.CLOSING, SessionPhase.CLOSED) and target is not None:
            self._maybe_checkpoint(force=True)

        nxt = None
        if phase == SessionPhase.CLOSED and self.session_mode == "nyse":
            try:
                nxt = next_open(now).isoformat()
            except RuntimeError:
                nxt = None

        label = None
        if session_minute is not None:
            label = close_label_for_session_minute(session_minute)

        status = RunnerStatus(
            phase=phase.value,
            session_mode=self.session_mode,
            now=now.isoformat(),
            target_tick=target,
            current_tick=self.simulation.current_tick,
            session_minute=session_minute,
            time_label=label,
            next_open=nxt,
            catching_up=catching_up,
            time_scale=self.time_scale,
            trading_date=self.recorder.trading_date if self.recorder else None,
        )
        self._last_status = status
        return status

    def run_until(self, wall_seconds: float, step_sec: float = 0.25) -> RunnerStatus:
        """Dev helper: poll for ``wall_seconds`` of clock time (ManualClock or Real)."""
        end = self.clock.now() + timedelta(seconds=wall_seconds)
        status = self.poll()
        while self.clock.now() < end:
            self.clock.sleep(
                step_sec / self.time_scale if self.session_mode == "nyse" else step_sec
            )
            status = self.poll()
        return status

    def close(self):
        if self.recorder is not None:
            self._maybe_checkpoint(force=True)
        if self.recorder is not None and not self.recorder._closed:
            self.recorder.finalize(
                {
                    "halt_counts": dict(self.simulation.halt_counts),
                    "total_fees": self.simulation.total_fees,
                    "trade_count": len(self.simulation.exchange.trade_history),
                }
            )

    @property
    def status(self) -> Optional[RunnerStatus]:
        return self._last_status
