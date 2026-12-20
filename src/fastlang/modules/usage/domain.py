"""When the daily limit resets. Vietnam has no daylight saving, so a fixed offset is enough."""

from datetime import datetime, time, timedelta, timezone

VIETNAM = timezone(timedelta(hours=7))


def local_day(current: datetime) -> str:
    return f"{current.astimezone(VIETNAM):%Y%m%d}"


def seconds_until_reset(current: datetime) -> int:
    local = current.astimezone(VIETNAM)
    midnight = datetime.combine(local.date() + timedelta(days=1), time(), VIETNAM)
    return int((midnight - local).total_seconds()) + 1
