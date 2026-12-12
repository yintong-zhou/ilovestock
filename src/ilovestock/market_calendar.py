"""Scheduled US equity sessions and regular-session closes."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
from pandas.tseries.holiday import (
    AbstractHolidayCalendar,
    GoodFriday,
    Holiday,
    USLaborDay,
    USMartinLutherKingJr,
    USMemorialDay,
    USPresidentsDay,
    USThanksgivingDay,
    nearest_workday,
    sunday_to_monday,
)

NY = ZoneInfo("America/New_York")


class USHolidays(AbstractHolidayCalendar):
    rules = [
        Holiday("New Year's Day", month=1, day=1, observance=sunday_to_monday),
        USMartinLutherKingJr,
        USPresidentsDay,
        GoodFriday,
        USMemorialDay,
        Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01", observance=nearest_workday),
        Holiday("Independence Day", month=7, day=4, observance=nearest_workday),
        USLaborDay,
        USThanksgivingDay,
        Holiday("Christmas Day", month=12, day=25, observance=nearest_workday),
        Holiday("Carter day of mourning", year=2025, month=1, day=9),
    ]


_SESSION = pd.offsets.CustomBusinessDay(calendar=USHolidays())


def sessions(start: date, end: date) -> pd.DatetimeIndex:
    return pd.date_range(start, end, freq=_SESSION)


def session_close(session: date) -> datetime:
    """Regular-session close in New York time for a scheduled trading date."""
    after_thanksgiving = session.month == 11 and session.weekday() == 4 and 23 <= session.day <= 29
    early = after_thanksgiving or (session.month, session.day) in ((7, 3), (12, 24))
    return datetime.combine(session, time(13 if early else 16), NY)


def market_now() -> datetime:
    return datetime.now(NY)


def last_closed_session(now: datetime) -> date:
    now = now.astimezone(NY)
    calendar = sessions(now.date() - timedelta(days=10), now.date())
    last_day = calendar[-1].date()
    return last_day if session_close(last_day) <= now else calendar[-2].date()


def last_week_session(day: date) -> date:
    monday = day - timedelta(days=day.weekday())
    return sessions(monday, monday + timedelta(days=4))[-1].date()
