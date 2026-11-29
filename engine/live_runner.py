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

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from simulation.calendar import (
    close_label_for_session_minute,
    next_open,
    phase_from_calendar,
    wall_to_session_minute,
)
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
        self._epoch: Optional[datetime] = None
        self._last_status: Optional[RunnerStatus] = None
        self._last_phase: Optional[SessionPhase] = None
        self._day_summary_written = False
        self._last_flushed_tick = -1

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
        trader_types = {
            str(t.trader_id): type(t).__name__ for t in self.simulation.traders
        }
        self.recorder = LiveDayRecorder(
            trading_date=date_str,
            symbols=list(self.simulation.companies.keys()),
            runs_dir=self.runs_dir,
            session_mode=self.session_mode,
            trader_types=trader_types,
        )
        self.simulation.recorder = self.recorder
        self._day_summary_written = False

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

    def _emit_books(self, tick: int, force: bool = False):
        if self.recorder is None:
            return
        for symbol in self.simulation.companies:
            state = self.simulation.build_market_state(symbol)
            self.recorder.record_book(tick, symbol, state, force=force)

    def _maybe_day_summary(self, phase: SessionPhase, tick: int):
        if self.recorder is None or self._day_summary_written:
            return
        if phase not in (SessionPhase.CLOSING, SessionPhase.CLOSED):
            return
        if self.session_mode == "nyse" and phase == SessionPhase.CLOSED:
            # Only write once we have actually traded this day
            if self.simulation.current_tick <= 0 and not self.simulation.exchange.trade_history:
                return
        elif phase != SessionPhase.CLOSING:
            return

        by_symbol = {}
        for sym in self.simulation.companies:
            book = self.simulation.exchange.get_book(sym)
            last = book.get_last_trade_price()
            by_symbol[sym] = {
                "last": last,
                "volume": book.current_volume,
                "best_bid": book.get_best_bid(),
                "best_ask": book.get_best_ask(),
            }
        self.recorder.record_day_summary(
            max(tick, self.simulation.current_tick),
            {
                "trading_date": self.recorder.trading_date,
                "trade_count": len(self.simulation.exchange.trade_history),
                "total_fees": round(self.simulation.total_fees, 4),
                "symbols": by_symbol,
                "halt_counts": dict(self.simulation.halt_counts),
            },
        )
        self._day_summary_written = True

    def poll(self) -> RunnerStatus:
        """Advance the simulation to the wall-clock target tick (catch-up if behind)."""
        self._ensure_started()
        now = self.clock.now()
        self._ensure_recorder(now)
        target, session_minute, phase = self.target_tick_at(now)

        catching_up = False
        prev_tick = self.simulation.current_tick
        if target is not None:
            self._ensure_horizon(target)
            if self.simulation.current_tick < target:
                catching_up = target - self.simulation.current_tick > 1
                self.simulation.advance_to(target)

        tick_for_events = (
            target if target is not None else self.simulation.current_tick
        )
        self._emit_session_if_changed(phase, tick_for_events or 0)

        if target is not None and self.recorder is not None:
            # Throttled book during real-time; force one snapshot after catch-up
            force_book = catching_up or self.simulation.current_tick != prev_tick
            self._emit_books(self.simulation.current_tick, force=force_book and catching_up)
            if not catching_up:
                self._emit_books(self.simulation.current_tick, force=False)
            if self.simulation.current_tick != self._last_flushed_tick:
                self.recorder.flush_tick()
                self._last_flushed_tick = self.simulation.current_tick

        self._maybe_day_summary(phase, tick_for_events or 0)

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
