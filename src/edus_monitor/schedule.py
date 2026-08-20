from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


COSTA_RICA = ZoneInfo("America/Costa_Rica")
CHECK_INTERVAL = timedelta(minutes=30)


def is_monitoring_window(now: datetime) -> bool:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    now.astimezone(COSTA_RICA)
    return True
