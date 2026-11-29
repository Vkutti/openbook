"""Exchange session lifecycle (America/New_York)."""

from enum import Enum
from datetime import time
from zoneinfo import ZoneInfo

EXCHANGE_TZ = ZoneInfo("America/New_York")

# Regular session bounds (inclusive open, exclusive close for continuous)
SESSION_OPEN = time(9, 30)
SESSION_CLOSE = time(16, 0)
PRE_OPEN_START = time(9, 0)


class SessionPhase(Enum):
    CLOSED = "closed"
    PRE_OPEN = "pre_open"
    OPENING_AUCTION = "opening_auction"
    CONTINUOUS = "continuous"
    CLOSING = "closing"


def phase_from_wall_time(now):
    """Map a timezone-aware datetime to a session phase.

    v1 schedule (America/New_York, weekdays):
      before 09:00 or after 16:00 → CLOSED
      09:00–09:30 → PRE_OPEN (accept, no match)
      09:30 exact minute → OPENING_AUCTION (then continuous)
      09:30–15:59 → CONTINUOUS
      16:00 minute → CLOSING
    Weekends → CLOSED.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local = now.astimezone(EXCHANGE_TZ)
    if local.weekday() >= 5:
        return SessionPhase.CLOSED

    t = local.time().replace(second=0, microsecond=0)
    if t < PRE_OPEN_START or t > SESSION_CLOSE:
        return SessionPhase.CLOSED
    if PRE_OPEN_START <= t < SESSION_OPEN:
        return SessionPhase.PRE_OPEN
    if t == SESSION_OPEN:
        return SessionPhase.OPENING_AUCTION
    if SESSION_OPEN < t < SESSION_CLOSE:
        return SessionPhase.CONTINUOUS
    # t == 16:00
    return SessionPhase.CLOSING


def allows_matching(phase: SessionPhase) -> bool:
    return phase in (
        SessionPhase.OPENING_AUCTION,
        SessionPhase.CONTINUOUS,
        SessionPhase.CLOSING,
    )


def allows_new_orders(phase: SessionPhase) -> bool:
    return phase in (
        SessionPhase.PRE_OPEN,
        SessionPhase.OPENING_AUCTION,
        SessionPhase.CONTINUOUS,
        SessionPhase.CLOSING,
    )
