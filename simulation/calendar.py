"""NYSE trading calendar helpers (America/New_York).

Uses ``pandas_market_calendars`` for holidays and early closes.
Regular session: 09:30–16:00 ET → 390 sim minutes (ticks) per day.
The last sim minute (15:59) is the close-print tick; UIs may label it as the 16:00 close.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from simulation.clock import MINUTES_PER_DAY
from simulation.session import EXCHANGE_TZ, SESSION_CLOSE, SESSION_OPEN

try:
    import pandas_market_calendars as mcal
except ImportError:  # pragma: no cover
    mcal = None


@lru_cache(maxsize=1)
def _nyse():
    if mcal is None:
        raise ImportError(
            "pandas_market_calendars is required for the NYSE calendar "
            "(pip install pandas_market_calendars)"
        )
    return mcal.get_calendar("NYSE")


def is_trading_day(d: date) -> bool:
    """True if NYSE is open for a regular or early-close equity session."""
    if isinstance(d, datetime):
        d = d.astimezone(EXCHANGE_TZ).date() if d.tzinfo else d.date()
    cal = _nyse()
    schedule = cal.schedule(start_date=d, end_date=d)
    return len(schedule) > 0


def session_bounds(d: date):
    """Return (open_dt, close_dt) as timezone-aware ET datetimes, or None if closed."""
    if isinstance(d, datetime):
        d = d.astimezone(EXCHANGE_TZ).date() if d.tzinfo else d.date()
    cal = _nyse()
    schedule = cal.schedule(start_date=d, end_date=d)
    if len(schedule) == 0:
        return None
    row = schedule.iloc[0]
    # pandas timestamps are UTC; convert to ET
    open_dt = row["market_open"].to_pydatetime().astimezone(EXCHANGE_TZ)
    close_dt = row["market_close"].to_pydatetime().astimezone(EXCHANGE_TZ)
    return open_dt, close_dt


def next_open(after: datetime) -> datetime:
    """Next NYSE regular open strictly after ``after`` (ET-aware)."""
    if after.tzinfo is None:
        raise ValueError("after must be timezone-aware")
    local = after.astimezone(EXCHANGE_TZ)
    d = local.date()
    for _ in range(15):  # search up to ~2 weeks
        bounds = session_bounds(d)
        if bounds is not None:
            open_dt, _ = bounds
            if open_dt > local:
                return open_dt
        d = d + timedelta(days=1)
    raise RuntimeError("could not find next NYSE open within search window")


def previous_close(before: datetime) -> datetime | None:
    """Most recent session close at or before ``before``, or None."""
    if before.tzinfo is None:
        raise ValueError("before must be timezone-aware")
    local = before.astimezone(EXCHANGE_TZ)
    d = local.date()
    for _ in range(15):
        bounds = session_bounds(d)
        if bounds is not None:
            _, close_dt = bounds
            if close_dt <= local:
                return close_dt
        d = d - timedelta(days=1)
    return None


def wall_to_session_minute(now: datetime) -> int | None:
    """Map wall time → session minute 0..389, or None if outside the session.

    Minute 0 = 09:30:00–09:30:59. Minute 389 = 15:59 (close-print tick).
    Early-close days use the calendar close; minutes past that close return None.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local = now.astimezone(EXCHANGE_TZ)
    bounds = session_bounds(local.date())
    if bounds is None:
        return None
    open_dt, close_dt = bounds
    if local < open_dt or local >= close_dt:
        return None
    minutes = int((local - open_dt).total_seconds() // 60)
    # Cap to regular 390-minute grid (early close may be shorter)
    if minutes < 0 or minutes >= MINUTES_PER_DAY:
        return None
    # If early close (e.g. 13:00), only minutes before close are valid — already handled
    max_minute = int((close_dt - open_dt).total_seconds() // 60) - 1
    if minutes > max_minute:
        return None
    return minutes


def session_minute_wall_clock(d: date, session_minute: int) -> datetime:
    """Wall-clock ET datetime for a session minute on trading date ``d``."""
    bounds = session_bounds(d)
    if bounds is None:
        raise ValueError(f"{d} is not a trading day")
    open_dt, _ = bounds
    return open_dt + timedelta(minutes=int(session_minute))


def close_label_for_session_minute(session_minute: int) -> str:
    """UI label. Minute 389 (15:59 close-print) displays as 16:00 close."""
    if session_minute >= MINUTES_PER_DAY - 1:
        return "16:00"
    total = 9 * 60 + 30 + int(session_minute)
    return f"{total // 60:02d}:{total % 60:02d}"


def phase_from_calendar(now: datetime):
    """Session phase using the NYSE calendar (holidays/weekends → CLOSED)."""
    from simulation.session import SessionPhase, PRE_OPEN_START

    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local = now.astimezone(EXCHANGE_TZ)
    bounds = session_bounds(local.date())
    if bounds is None:
        return SessionPhase.CLOSED

    open_dt, close_dt = bounds
    t = local.time().replace(second=0, microsecond=0)
    pre_open = datetime.combine(local.date(), PRE_OPEN_START, tzinfo=EXCHANGE_TZ)

    if local < pre_open or local > close_dt:
        return SessionPhase.CLOSED
    if pre_open <= local < open_dt:
        return SessionPhase.PRE_OPEN
    if open_dt <= local < open_dt + timedelta(minutes=1):
        return SessionPhase.OPENING_AUCTION
    if local < close_dt - timedelta(minutes=1):
        return SessionPhase.CONTINUOUS
    if local < close_dt:
        return SessionPhase.CLOSING
    return SessionPhase.CLOSED
