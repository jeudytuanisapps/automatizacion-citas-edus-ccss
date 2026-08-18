from datetime import datetime, time
from zoneinfo import ZoneInfo


COSTA_RICA = ZoneInfo("America/Costa_Rica")
MORNING = (time(5, 0), time(8, 0))
EVENING = (time(22, 0), time(0, 0))


def is_monitoring_window(now: datetime) -> bool:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local_time = now.astimezone(COSTA_RICA).time().replace(tzinfo=None)
    return MORNING[0] <= local_time < MORNING[1] or local_time >= EVENING[0]
