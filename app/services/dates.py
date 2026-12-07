from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo


LIMA = ZoneInfo("America/Lima")


def lima(value):
    if isinstance(value, datetime):
        instant = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return instant.astimezone(LIMA).strftime("%d/%m/%Y %H:%M")
    return value.strftime("%d/%m/%Y") if value else "—"


def lima_today():
    return datetime.now(LIMA).date()


def utc_boundary(value: date):
    return datetime.combine(value, time.min, LIMA).astimezone(timezone.utc).replace(tzinfo=None)

