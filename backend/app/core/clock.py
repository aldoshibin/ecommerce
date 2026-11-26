"""The store's calendar. India has no daylight saving, so a fixed +05:30 offset is exact."""
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")


def store_today() -> date:
    return datetime.now(IST).date()
