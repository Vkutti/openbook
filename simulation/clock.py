"""Clocks for simulation and live exchange.

SimClock: discrete trading-minute calendar (batch research runs).
Clock / RealClock / ManualClock: injectable wall time for the live worker.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta
import time as time_mod
from zoneinfo import ZoneInfo

from simulation.session import EXCHANGE_TZ

MINUTES_PER_DAY = 390
OPEN_MINUTE = 9 * 60 + 30  # 09:30 from midnight
CLOSE_MINUTE = 16 * 60  # 16:00 from midnight


class Clock(ABC):
    """Injectable time source for the live engine."""

    @abstractmethod
    def now(self) -> datetime:
        """Timezone-aware current time."""

    @abstractmethod
    def sleep(self, seconds: float) -> None:
        """Block or advance by ``seconds``."""


class RealClock(Clock):
    """Wall clock in America/New_York."""

    def __init__(self, tz: ZoneInfo = EXCHANGE_TZ):
        self.tz = tz

    def now(self) -> datetime:
        return datetime.now(self.tz)

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time_mod.sleep(seconds)


class ManualClock(Clock):
    """Deterministic clock for tests — sleep advances time without waiting."""

    def __init__(self, start: datetime | None = None):
        if start is None:
            start = datetime(2024, 6, 3, 9, 0, 0, tzinfo=EXCHANGE_TZ)  # weekday
        if start.tzinfo is None:
            raise ValueError("start must be timezone-aware")
        self._now = start.astimezone(EXCHANGE_TZ)

    def now(self) -> datetime:
        return self._now

    def sleep(self, seconds: float) -> None:
        self._now = self._now + timedelta(seconds=seconds)

    def set(self, when: datetime) -> None:
        if when.tzinfo is None:
            raise ValueError("when must be timezone-aware")
        self._now = when.astimezone(EXCHANGE_TZ)


class SimClock:
    """Trading-minute calendar clock (NYSE-style session labels).

    1 simulation tick = 1 trading minute.
    Session: 09:30–16:00 → 390 minutes per day.
    """

    def __init__(self, minute_index=0):
        self.minute_index = int(minute_index)

    def advance_to(self, minute_index):
        self.minute_index = int(minute_index)

    @property
    def day(self):
        """0-based trading day index."""
        return self.minute_index // MINUTES_PER_DAY

    @property
    def session_minute(self):
        """Minutes since today's open (0..389)."""
        return self.minute_index % MINUTES_PER_DAY

    @property
    def clock_minute(self):
        """Minutes since midnight on the session template clock."""
        return OPEN_MINUTE + self.session_minute

    @property
    def hour(self):
        return self.clock_minute // 60

    @property
    def minute(self):
        return self.clock_minute % 60

    @property
    def is_open(self):
        return OPEN_MINUTE <= self.clock_minute < CLOSE_MINUTE

    @property
    def is_end_of_day(self):
        return self.session_minute == MINUTES_PER_DAY - 1

    def label(self):
        return f"Day {self.day + 1} {self.hour:02d}:{self.minute:02d}"

    def to_hours(self):
        """Trading hours elapsed from sim start (continuous trading-time axis)."""
        return self.minute_index / 60.0

    def to_days(self):
        """Trading days elapsed from sim start (fractional)."""
        return self.minute_index / float(MINUTES_PER_DAY)

    @staticmethod
    def total_minutes(days):
        return int(days) * MINUTES_PER_DAY

    @staticmethod
    def from_minute_index(minute_index):
        return SimClock(minute_index)

    def __repr__(self):
        return f"SimClock({self.label()}, idx={self.minute_index})"
