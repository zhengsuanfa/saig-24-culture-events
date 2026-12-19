"""Injectable clock per Space. Organisation spaces use the system clock; demo
spaces use a frozen value advanced explicitly. The OS clock is never changed."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from .db import utcnow
from .models import Space

TZ = ZoneInfo("Asia/Shanghai")


def space_now(space: Space) -> datetime:
    if space.clock_mode == "frozen" and space.clock_value is not None:
        return space.clock_value
    return utcnow()


def now_for(db: Session, space_id: str) -> datetime:
    sp = db.get(Space, space_id)
    return space_now(sp) if sp else utcnow()


def set_clock(space: Space, value: datetime) -> None:
    if space.kind != "demo":
        raise PermissionError("only demo spaces have an adjustable clock")
    space.clock_mode = "frozen"
    space.clock_value = value.astimezone(timezone.utc)


def reminder_due(start_at: datetime, tz: str = "Asia/Shanghai") -> datetime:
    """Day before the event start date, 14:00 local time."""
    z = ZoneInfo(tz)
    local = start_at.astimezone(z)
    d = (local - timedelta(days=1)).date()
    return datetime(d.year, d.month, d.day, 14, 0, tzinfo=z).astimezone(timezone.utc)


def local(dt: datetime, tz: str = "Asia/Shanghai") -> datetime:
    return dt.astimezone(ZoneInfo(tz))


def fmt_range(start: datetime, end: datetime, tz: str = "Asia/Shanghai") -> str:
    s, e = local(start, tz), local(end, tz)
    if s.date() == e.date():
        return f"{s:%Y.%m.%d} {s:%H:%M}–{e:%H:%M}"
    return f"{s:%Y.%m.%d %H:%M}–{e:%Y.%m.%d %H:%M}"


def iso(dt):
    """ISO-8601 in Asia/Shanghai (+08:00) for readability; always offset-aware."""
    return dt.astimezone(TZ).isoformat() if dt else None
