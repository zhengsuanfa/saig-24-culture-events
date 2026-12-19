"""Public registration: validation → (BEGIN IMMEDIATE) idempotency check →
event state → duplicate check → atomic conditional seat reservation → insert
registration + consent + outbox → store idempotent response → commit."""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime
from typing import Optional, Tuple

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..clock import iso, now_for
from ..errors import AppError, Conflict, NotFound, ValidationFailed
from ..models import Checkin, Consent, Event, IdempotencyRecord, MessageOutbox, Registration
from ..security import mask_contact, normalize_contact, sha256_hex
from . import notify
from .events import CONSENT_VERSION, consent_text, effective_status, public_view_fields

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _receipt_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(6))


def validate_input(alias: str, contact: str, consent: bool) -> Tuple[str, str, str]:
    errors = {}
    alias = (alias or "").strip()
    if not alias:
        errors["alias"] = "请填写称呼"
    elif len(alias) > 20:
        errors["alias"] = "称呼不超过 20 个字"
    ctype = cnorm = ""
    try:
        ctype, cnorm = normalize_contact(contact)
    except ValidationFailed as e:
        errors.update(e.details or {"contact": e.message})
    if errors:
        raise ValidationFailed("报名信息不完整或格式不正确", details=errors)
    if not consent:
        raise AppError("请先阅读并勾选报名信息用途告知", code="CONSENT_REQUIRED", status=422,
                       details={"consent": "required"})
    return alias, ctype, cnorm


def get_public_event(db: Session, slug: str) -> Event:
    ev = db.scalar(select(Event).where(Event.slug == slug))
    if ev is None or ev.status == "draft" or ev.published_snapshot is None:
        raise NotFound("活动不存在或尚未发布")
    return ev


def request_hash(slug: str, body: dict) -> str:
    return hashlib.sha256(json.dumps({"slug": slug, **body}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def register(db: Session, slug: str, body: dict, idem_key: Optional[str]) -> Tuple[int, dict]:
    if not idem_key or len(idem_key) < 8 or len(idem_key) > 100:
        raise AppError("缺少 Idempotency-Key 请求头（8–100 字符）", code="IDEMPOTENCY_KEY_REQUIRED", status=400)
    rh = request_hash(slug, body)
    scope = f"register:{slug}"
    # the first statement of the session opens BEGIN IMMEDIATE -> write lock held until commit
    prev = db.get(IdempotencyRecord, {"key": idem_key, "scope": scope})
    if prev is not None:
        if prev.request_hash != rh:
            raise Conflict("同一 Idempotency-Key 不能用于不同的报名内容", code="IDEMPOTENCY_CONFLICT")
        return prev.status_code, dict(prev.response, idempotent_replay=True)

    alias, ctype, cnorm = validate_input(body.get("alias", ""), body.get("contact", ""), bool(body.get("consent")))
    ev = get_public_event(db, slug)
    now = now_for(db, ev.space_id)
    status = effective_status(ev, now)
    if status == "closed":
        raise Conflict("报名已截止", code="DEADLINE_PASSED")
    if status in ("ended", "cancelled"):
        raise Conflict("活动已结束或已取消", code="CLOSED")
    dup = db.scalar(select(Registration.id).where(Registration.event_id == ev.id, Registration.contact_norm == cnorm,
                                                   Registration.status == "active"))
    if dup:
        raise Conflict("该联系方式已报名本活动，每人限报 1 位", code="DUPLICATE")
    pv = public_view_fields(ev)
    # atomic conditional reservation: never exceeds capacity, never negative
    res = db.execute(update(Event).where(Event.id == ev.id, Event.seats_taken < pv["capacity"])
                     .values(seats_taken=Event.seats_taken + 1))
    if res.rowcount != 1:
        raise Conflict("名额已满", code="FULL")
    cancel_token = secrets.token_urlsafe(24)
    code = _receipt_code()
    while db.scalar(select(Registration.id).where(Registration.event_id == ev.id, Registration.receipt_code == code)):
        code = _receipt_code()
    reg = Registration(event_id=ev.id, alias=alias, contact_type=ctype, contact_norm=cnorm,
                       contact_masked=mask_contact(ctype, cnorm), status="active", remind_opt_in=bool(body.get("remind", True)),
                       receipt_code=code, cancel_token_hash=sha256_hex(cancel_token), created_at=now)
    db.add(reg)
    try:
        db.flush()
    except IntegrityError:
        raise Conflict("该联系方式已报名本活动，每人限报 1 位", code="DUPLICATE")
    db.add(Consent(registration_id=reg.id, event_id=ev.id, purpose_text=consent_text(ev), purpose_version=CONSENT_VERSION,
                   remind_opt_in=reg.remind_opt_in, granted_at=now))
    notify.schedule_for_registration(db, ev, reg, now)
    db.flush()
    db.refresh(ev)
    response = receipt(ev, reg, cancel_token=cancel_token)
    db.add(IdempotencyRecord(key=idem_key, scope=scope, request_hash=rh, status_code=201, response=response, created_at=now))
    return 201, response


def receipt(ev: Event, reg: Registration, cancel_token: str = "") -> dict:
    pv = public_view_fields(ev)
    channel = "email" if reg.contact_type == "email" else "sms"
    return {
        "receipt_code": reg.receipt_code, "status": reg.status, "alias": reg.alias, "contact_masked": reg.contact_masked,
        "created_at": iso(reg.created_at), "remaining": max(0, pv["capacity"] - ev.seats_taken), "cancel_token": cancel_token,
        "confirmation": {"status": "queued", "channel": channel, "sandbox": True,
                         "note": "确认通知已进入发送队列；本环境投递到本地收件器/短信沙箱，不会发往真实邮箱或手机"},
        "event": {"title": pv["title"], "start_at": iso(pv["start_at"]), "end_at": iso(pv["end_at"]),
                  "location": pv["location"], "checkin_time": pv["checkin_time"]},
    }


def find_by_token(db: Session, ev: Event, token: str) -> Registration:
    reg = db.scalar(select(Registration).where(Registration.event_id == ev.id, Registration.cancel_token_hash == sha256_hex(token)))
    if reg is None:
        raise NotFound("回执不存在")
    return reg


def cancel(db: Session, ev: Event, reg: Registration, now: datetime, actor: str) -> dict:
    if reg.status != "active":
        raise Conflict("该报名已取消或已清理", code="NOT_ACTIVE")
    reg.status = "cancelled"
    reg.cancelled_at = now
    db.execute(update(Event).where(Event.id == ev.id, Event.seats_taken > 0).values(seats_taken=Event.seats_taken - 1))
    notify.cancel_pending_for_registration(db, reg.id, now, f"报名已取消（{actor}）")
    chk = db.scalar(select(Checkin).where(Checkin.registration_id == reg.id))
    if chk:
        db.delete(chk)
    db.flush()
    db.refresh(ev)
    return {"status": "cancelled", "remaining": max(0, public_view_fields(ev)["capacity"] - ev.seats_taken)}


def purge_registration(db: Session, ev: Event, reg: Registration, now: datetime, reason: str, free_seat: bool) -> None:
    """Irreversibly removes personal data (alias, contact, message bodies).
    free_seat=True  → organiser deletion before the event: seat released, status 'deleted'.
    free_seat=False → retention purge after the event: anonymous row kept for statistics ('purged')."""
    if reg.status == "active":
        if free_seat:
            db.execute(update(Event).where(Event.id == ev.id, Event.seats_taken > 0).values(seats_taken=Event.seats_taken - 1))
            chk = db.scalar(select(Checkin).where(Checkin.registration_id == reg.id))
            if chk:
                db.delete(chk)
            reg.status = "deleted"
        else:
            reg.status = "purged"
    notify.cancel_pending_for_registration(db, reg.id, now, reason)
    reg.alias = "已删除"
    reg.contact_norm = None
    reg.contact_masked = "已删除"
    reg.purged_at = now
    for m in db.scalars(select(MessageOutbox).where(MessageOutbox.registration_id == reg.id)).all():
        m.recipient_masked = "已删除"
        m.body = "（内容已随个人信息删除）"
    db.flush()


def counts(db: Session, ev: Event) -> dict:
    active = db.scalar(select(func.count()).select_from(Registration).where(Registration.event_id == ev.id, Registration.status == "active"))
    return {"active": active or 0}
