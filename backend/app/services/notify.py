"""Notification outbox. Rows are written inside the same transaction as the
registration / publish that causes them. Dedupe key = event:registration:kind:
schedule_version, so re-triggering never creates a second message for the same
target and version; a reschedule supersedes the old version's reminders."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..clock import fmt_range, local, reminder_due
from ..models import Event, MessageOutbox, Receipt, Registration, new_id
from .events import public_view_fields, short_title

PENDING = ("queued", "retry", "sending")


def org_name() -> str:
    from ..config import get_settings
    return get_settings().org_name


def _channel(reg: Registration) -> str:
    return "email" if reg.contact_type == "email" else "sms"


def message_id(outbox_id: str) -> str:
    return f"<{outbox_id}@saig24.local>"


def confirmation_text(ev: Event, reg: Registration) -> tuple:
    pv = public_view_fields(ev)
    t = short_title(pv["title"])
    when = fmt_range(pv["start_at"], pv["end_at"], ev.timezone)
    checkin = f"，{pv['checkin_time']} 签到" if pv["checkin_time"] else ""
    subject = f"【{org_name()}】报名成功：{t}"
    body = (f"【{org_name()}】{reg.alias}，你已成功报名「{pv['title']}」。时间：{when}{checkin}；地点：{pv['location']}。"
            f"回执码 {reg.receipt_code}，签到时出示。如需取消请使用报名回执页。报名信息仅用于本次活动签到与通知。")
    return subject, body


def reminder_text(ev: Event, reg_alias: Optional[str] = None) -> tuple:
    pv = public_view_fields(ev)
    st = local(pv["start_at"], ev.timezone)
    t = short_title(pv["title"])
    meet = pv["meet_point"] or pv["location"]
    checkin = pv["checkin_time"] or f"{st:%H:%M}"
    subject = f"【{org_name()}】明天 {st:%H:%M}，{t}"
    body = f"【{org_name()}】明天{st:%H:%M}，{t}。请于{checkin}到{meet}签到。"
    if reg_alias:
        body = f"{reg_alias}，" + body
    return subject, body


def enqueue(db: Session, ev: Event, reg: Registration, kind: str, due_at: datetime, now: datetime) -> Optional[MessageOutbox]:
    key = f"{ev.id}:{reg.id}:{kind}:{ev.schedule_version}"
    if db.scalar(select(MessageOutbox.id).where(MessageOutbox.dedupe_key == key)):
        return None
    subject, body = confirmation_text(ev, reg) if kind == "confirmation" else reminder_text(ev, reg.alias)
    oid = new_id("msg")
    row = MessageOutbox(id=oid, space_id=ev.space_id, event_id=ev.id, registration_id=reg.id, kind=kind,
                        schedule_version=ev.schedule_version, dedupe_key=key, channel=_channel(reg),
                        recipient_masked=reg.contact_masked, subject=subject, body=body, status="queued",
                        due_at=due_at, next_attempt_at=None, created_at=now, updated_at=now)
    row.message_id = message_id(oid)
    row.provider = "local-smtp-sink" if row.channel == "email" else "sms-sandbox"
    db.add(row)
    return row


def schedule_for_registration(db: Session, ev: Event, reg: Registration, now: datetime) -> List[MessageOutbox]:
    out = []
    c = enqueue(db, ev, reg, "confirmation", now, now)
    if c:
        out.append(c)
    if ev.reminders_enabled and reg.remind_opt_in:
        pv = public_view_fields(ev)
        due = reminder_due(pv["start_at"], ev.timezone)
        if now < pv["start_at"]:
            # late registrations after the due time get the reminder immediately (补发)
            r = enqueue(db, ev, reg, "reminder", max(due, now) if now > due else due, now)
            if r:
                out.append(r)
    return out


def supersede_old(db: Session, ev: Event, now: datetime) -> int:
    """Reminders of older schedule versions that have not been handed to a provider are voided."""
    rows = db.scalars(select(MessageOutbox).where(
        MessageOutbox.event_id == ev.id, MessageOutbox.kind == "reminder",
        MessageOutbox.schedule_version < ev.schedule_version,
        MessageOutbox.status.in_(("queued", "retry", "dead")))).all()
    for r in rows:
        r.status = "superseded"
        r.updated_at = now
        db.add(Receipt(outbox_id=r.id, kind="superseded", provider=r.provider, detail=f"改期至版本 {ev.schedule_version}，旧提醒作废", at=now))
    return len(rows)


def schedule_reminders_all(db: Session, ev: Event, now: datetime) -> int:
    regs = db.scalars(select(Registration).where(Registration.event_id == ev.id, Registration.status == "active")).all()
    n = 0
    pv = public_view_fields(ev)
    if not ev.reminders_enabled or now >= pv["start_at"]:
        return 0
    due = reminder_due(pv["start_at"], ev.timezone)
    for reg in regs:
        if reg.remind_opt_in and enqueue(db, ev, reg, "reminder", max(due, now) if now > due else due, now):
            n += 1
    return n


def cancel_pending_for_registration(db: Session, reg_id: str, now: datetime, reason: str) -> int:
    res = db.execute(update(MessageOutbox).where(
        MessageOutbox.registration_id == reg_id, MessageOutbox.status.in_(("queued", "retry"))).values(
        status="cancelled", last_error=reason, updated_at=now))
    return res.rowcount or 0


def cancel_pending_reminders(db: Session, ev: Event, now: datetime) -> int:
    res = db.execute(update(MessageOutbox).where(
        MessageOutbox.event_id == ev.id, MessageOutbox.kind == "reminder",
        MessageOutbox.status.in_(("queued", "retry"))).values(status="cancelled", last_error="组织者关闭了自动提醒", updated_at=now))
    return res.rowcount or 0
