"""Event lifecycle: create, edit (draft), publish (snapshot + schedule version),
serialisation for organiser and public views."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import iso, now_for, reminder_due
from ..config import get_settings
from ..errors import NotFound, ValidationFailed
from ..models import Event, Space

SCHEDULE_FIELDS = ("start_at", "end_at", "checkin_time", "location", "meet_point")
PUBLIC_FIELDS = ("title", "subtitle", "start_at", "end_at", "checkin_time", "location", "meet_point",
                 "fee_cents", "capacity", "registration_deadline")

CONSENT_VERSION = "2026-12-v1"


def consent_text(ev: Event) -> str:
    return f"我已知悉：报名信息（称呼、联系方式）仅用于「{short_title(ev.title)}」本次活动的签到与通知，活动结束 {ev.retention_days} 天后删除，不用于其他活动或营销。"


def short_title(title: str) -> str:
    return re.split(r"[｜|]", title)[0].strip()


def split_title(ev_title: str, subtitle: str) -> tuple:
    parts = re.split(r"[｜|]", ev_title, maxsplit=1)
    main = parts[0].strip()
    sub = subtitle.strip() or (parts[1].strip() if len(parts) > 1 else "")
    return main, sub


def register_url(slug: str) -> str:
    return f"{get_settings().public_base_url}/events/{slug}/register"


def make_slug(db: Session, title: str, hint: str = "") -> str:
    base = hint or "event"
    base = re.sub(r"[^a-z0-9-]", "", base.lower())[:40] or "event"
    for _ in range(10):
        slug = f"{base}-{secrets.token_hex(3)}"
        if not db.scalar(select(Event.id).where(Event.slug == slug)):
            return slug
    raise RuntimeError("slug exhausted")


def deadline_of(ev: Event, snap: Optional[dict] = None) -> datetime:
    if snap is not None:
        if snap.get("registration_deadline"):
            return datetime.fromisoformat(snap["registration_deadline"])
        return datetime.fromisoformat(snap["start_at"])
    return ev.registration_deadline or ev.start_at


def validate_times(start: datetime, end: datetime, deadline: Optional[datetime], checkin: str, tz: str) -> None:
    errors = {}
    if end <= start:
        errors["end_at"] = "结束时间必须晚于开始时间"
    if end - start > timedelta(hours=24):
        errors["end_at"] = "单场活动不超过 24 小时"
    if deadline is not None and deadline > start:
        errors["registration_deadline"] = "报名截止不能晚于活动开始"
    if checkin:
        from ..clock import local
        st = local(start, tz)
        h, m = map(int, checkin.split(":"))
        if (h, m) > (st.hour, st.minute):
            errors["checkin_time"] = "签到时间应不晚于开始时间"
    if errors:
        raise ValidationFailed("时间设置无效", details=errors)


def create_event(db: Session, space: Space, data: Dict[str, Any], slug_hint: str = "") -> Event:
    validate_times(data["start_at"], data["end_at"], data.get("registration_deadline"), data.get("checkin_time", ""),
                   data.get("timezone", "Asia/Shanghai"))
    ev = Event(space_id=space.id, slug=make_slug(db, data["title"], slug_hint), status="draft", schedule_version=1,
               seats_taken=0, **data)
    ev.created_at = now_for(db, space.id)
    ev.updated_at = ev.created_at
    db.add(ev)
    db.flush()
    return ev


def get_event(db: Session, space_id: str, event_id: str) -> Event:
    ev = db.get(Event, event_id)
    if ev is None or ev.space_id != space_id:
        # do not reveal whether the event exists in another space
        raise NotFound("活动不存在或不属于当前账号")
    return ev


def snapshot(ev: Event) -> dict:
    out = {}
    for f in PUBLIC_FIELDS:
        v = getattr(ev, f)
        # normalise to UTC so DB round-trips never look like a schedule change
        out[f] = v.astimezone(timezone.utc).isoformat() if isinstance(v, datetime) else v
    return out


def fields_hash(ev: Event, snap: Optional[dict] = None) -> str:
    snap = snap or snapshot(ev)
    payload = {k: snap.get(k) for k in PUBLIC_FIELDS}
    payload["register_url"] = register_url(ev.slug)
    payload["title"] = snap.get("title")
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def pending_changes(ev: Event) -> List[str]:
    if ev.published_snapshot is None:
        return []
    cur = snapshot(ev)
    return [k for k in PUBLIC_FIELDS if cur.get(k) != ev.published_snapshot.get(k)]


def schedule_changed(ev: Event) -> bool:
    return any(k in SCHEDULE_FIELDS for k in pending_changes(ev))


def public_view_fields(ev: Event) -> dict:
    """What the public sees: the published snapshot (never unpublished drafts)."""
    snap = ev.published_snapshot or snapshot(ev)
    return {
        "title": snap["title"], "subtitle": snap["subtitle"],
        "start_at": datetime.fromisoformat(snap["start_at"]), "end_at": datetime.fromisoformat(snap["end_at"]),
        "checkin_time": snap["checkin_time"], "location": snap["location"], "meet_point": snap["meet_point"],
        "fee_cents": snap["fee_cents"], "capacity": snap["capacity"],
        "registration_deadline": deadline_of(ev, snap),
    }


def effective_status(ev: Event, now: datetime) -> str:
    if ev.status == "cancelled":
        return "cancelled"
    if ev.status == "draft":
        return "draft"
    pv = public_view_fields(ev)
    if now >= pv["end_at"]:
        return "ended"
    if now >= pv["registration_deadline"]:
        return "closed"
    return "published"


def serialize_event(db: Session, ev: Event) -> dict:
    now = now_for(db, ev.space_id)
    pv = public_view_fields(ev) if ev.published_snapshot else None
    start_for_reminder = pv["start_at"] if pv else ev.start_at
    return {
        "id": ev.id, "slug": ev.slug, "title": ev.title, "subtitle": ev.subtitle, "theme": ev.theme,
        "status": effective_status(ev, now), "timezone": ev.timezone,
        "start_at": iso(ev.start_at), "end_at": iso(ev.end_at), "checkin_time": ev.checkin_time,
        "location": ev.location, "meet_point": ev.meet_point, "fee_cents": ev.fee_cents, "capacity": ev.capacity,
        "budget_cents": ev.budget_cents, "equipment": ev.equipment or {}, "owners": ev.owners or [],
        "registration_deadline": iso(deadline_of(ev)), "retention_days": ev.retention_days,
        "reminders_enabled": ev.reminders_enabled, "schedule_version": ev.schedule_version,
        "archive_categories": ev.archive_categories or [],
        "published_version": ev.published_version,
        "needs_republish": bool(ev.published_snapshot) and bool(pending_changes(ev)),
        "pending_changes": pending_changes(ev),
        "seats_taken": ev.seats_taken, "remaining": max(0, (pv["capacity"] if pv else ev.capacity) - ev.seats_taken),
        "register_url": register_url(ev.slug), "reminder_due_at": iso(reminder_due(start_for_reminder, ev.timezone)),
        "created_at": iso(ev.created_at), "updated_at": iso(ev.updated_at), "now": iso(now),
    }
