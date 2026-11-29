"""Session state machine driven by an injectable Clock."""

from __future__ import annotations

from simulation.calendar import phase_from_calendar
from simulation.clock import Clock, RealClock
from simulation.session import SessionPhase

# always_open: portfolio/demo mode — market stays CONTINUOUS regardless of calendar.
# nyse: America/New_York + NYSE holidays via pandas_market_calendars.
SESSION_MODES = ("always_open", "nyse")


class SessionController:
    def __init__(self, clock: Clock | None = None, mode: str = "always_open"):
        if mode not in SESSION_MODES:
            raise ValueError(f"mode must be one of {SESSION_MODES}")
        self.clock = clock or RealClock()
        self.mode = mode
        self.phase = SessionPhase.CLOSED
        self._last_phase = SessionPhase.CLOSED

    def poll(self) -> SessionPhase:
        """Recompute phase. Returns the current phase."""
        self._last_phase = self.phase
        if self.mode == "always_open":
            self.phase = SessionPhase.CONTINUOUS
        else:
            self.phase = phase_from_calendar(self.clock.now())
        return self.phase

    @property
    def transitioned(self) -> bool:
        return self.phase != self._last_phase

    @property
    def entered(self) -> SessionPhase | None:
        if self.transitioned:
            return self.phase
        return None
