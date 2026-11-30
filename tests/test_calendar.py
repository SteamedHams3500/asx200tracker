from __future__ import annotations

from datetime import date, datetime, timezone

from radar.calendar import last_completed_session


def _session(moment: datetime, holidays: set[date] | None = None) -> date:
    return last_completed_session(
        moment,
        tz_name="Australia/Sydney",
        close_hour=16,
        close_minute=0,
        close_buffer_minutes=10,
        holidays=holidays,
    )


def test_weekend_rolls_back_to_friday():
    saturday_evening = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)
    assert _session(saturday_evening) == date(2026, 11, 27)


def test_before_close_uses_the_previous_session():
    monday_morning = datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)  # 11:00 Sydney
    assert _session(monday_morning) == date(2026, 11, 27)


def test_holiday_is_not_a_session():
    tuesday_after_close = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)
    assert _session(tuesday_after_close, {date(2026, 12, 1)}) == date(2026, 11, 30)
