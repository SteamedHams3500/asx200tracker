"""ASX session dates.

Public holidays are not assumed. Add closure dates under market.holidays in
config.yaml. Until then, only weekends are skipped.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def as_sydney(now: datetime, tz_name: str) -> datetime:
    """Return `now` in the market timezone. Naive datetimes are treated as UTC."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=ZoneInfo("UTC"))
    return now.astimezone(ZoneInfo(tz_name))


def market_today(now: datetime, tz_name: str) -> date:
    return as_sydney(now, tz_name).date()


def last_completed_session(
    now: datetime,
    *,
    tz_name: str,
    close_hour: int,
    close_minute: int,
    close_buffer_minutes: int,
    holidays: frozenset[date] | set[date] | None = None,
) -> date:
    """Last weekday session whose closing auction should already be in the daily bar.

    Before close + buffer, today's bar is still forming, so the session is the
    previous one. Weekends and configured holidays are never sessions.
    """
    closed = holidays or set()
    local = as_sydney(now, tz_name)
    ready = local.replace(
        hour=close_hour,
        minute=close_minute,
        second=0,
        microsecond=0,
    ) + timedelta(minutes=close_buffer_minutes)
    session = local.date()
    if local < ready:
        session -= timedelta(days=1)
    while session.weekday() >= 5 or session in closed:
        session -= timedelta(days=1)
    return session
