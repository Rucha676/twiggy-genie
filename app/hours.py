from datetime import datetime, time
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

def within_hours(open_hours: str, now: datetime) -> bool:
    start, end = (time.fromisoformat(p) for p in open_hours.split("-"))
    t = now.astimezone(IST).time()
    return start <= t < end if start <= end else t >= start or t < end

def is_orderable(is_open: bool, open_hours: str, now: datetime, enforce_hours: bool = False) -> bool:
    """is_open=False always blocks. The clock check is an opt-in extra restriction."""
    return is_open and (not enforce_hours or within_hours(open_hours, now))
