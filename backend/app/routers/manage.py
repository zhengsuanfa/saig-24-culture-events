"""Organiser-side registration management, check-in, archives, notifications,
report and export. Every handler resolves the event through the caller's space."""
from __future__ import annotations

import csv
import hashlib
import io
import struct
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..clock import iso, now_for
from ..config import get_settings
from ..db import get_db
from ..deps import Principal, principal
from ..errors import AppError, Conflict, NotFound, ValidationFailed
from ..models import Archive, AuditLog, Checkin, Event, MessageOutbox, Receipt, Registration
from ..schemas import CheckinIn, ReportIn, SummaryGenerateIn
from ..services import jobs as jobsvc
from ..services import notify
from ..services.events import get_event, public_view_fields
from ..services.registration import cancel, purge_registration
from ..services.report import build_report
from .events import audit

router = APIRouter(tags=["registrations"])


def _latest_status(db: Session, reg_id: str, kind: str) -> Optional[str]:
    return db.scalar(select(MessageOutbox.status).where(MessageOutbox.registration_id == reg_id, MessageOutbox.kind == kind)
                     .order_by(MessageOutbox.schedule_version.desc(), MessageOutbox.created_at.desc()).limit(1))


def serialize_reg(db: Session, r: Registration) -> dict:
    chk = db.scalar(select(Checkin.checked_in_at).where(Checkin.registration_id == r.id))
    return {"id": r.id, "alias": r.alias, "contact_masked": r.contact_masked, "contact_type": r.contact_type, "status": r.status,
            "remind_opt_in": r.remind_opt_in, "created_at": iso(r.created_at), "checked_in_at": iso(chk), "receipt_code": r.receipt_code,
            "confirmation_status": _latest_status(db, r.id, "confirmation"), "reminder_status": _latest_status(db, r.id, "reminder")}


@router.get("/events/{event_id}/registrations", summary="Registration list (masked contacts only)")
def list_regs(event_id: str, q: str = "", status: str = "", page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100),
              p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    stmt = select(Registration).where(Registration.event_id == ev.id)
    if q:
        stmt = stmt.where(or_(Registration.alias.contains(q.strip()), Registration.receipt_code == q.strip().upper()))
    if status == "checked_in":
        stmt = stmt.where(Registration.id.in_(select(Checkin.registration_id).where(Checkin.event_id == ev.id)))
    elif status == "not_checked_in":
        stmt = stmt.where(Registration.status == "active", Registration.id.not_in(select(Checkin.registration_id).where(Checkin.event_id == ev.id)))
    elif status:
        stmt = stmt.where(Registration.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Registration.created_at.desc(), Registration.id).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [serialize_reg(db, r) for r in rows], "total": total, "page": page, "page_size": page_size}


def _reg(db: Session, ev: Event, rid: str) -> Registration:
    r = db.get(Registration, rid)
    if r is None or r.event_id != ev.id:
        raise NotFound("报名不存在")
    return r


@router.post("/events/{event_id}/registrations/{rid}/cancel", summary="Organiser cancels a registration (frees the seat)")
def admin_cancel(event_id: str, rid: str, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    r = _reg(db, ev, rid)
    cancel(db, ev, r, now_for(db, p.space.id), "组织者")
    audit(db, p, ev, "registration.cancel", r.receipt_code, request)
    db.commit()
    return serialize_reg(db, r)


@router.delete("/events/{event_id}/registrations/{rid}", summary="Delete personal data of one registration (irreversible)")
def admin_delete(event_id: str, rid: str, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    r = _reg(db, ev, rid)
    code = r.receipt_code
    purge_registration(db, ev, r, now_for(db, p.space.id), "组织者删除个人信息", free_seat=True)
    audit(db, p, ev, "registration.delete", code, request)
    db.commit()
    return {"deleted": True}


@router.get("/events/{event_id}/export", summary="CSV export of this event only; reason required; audited")
def export(event_id: str, request: Request, reason: str = Query(..., min_length=2, max_length=100), format: str = "csv",
           p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    regs = db.scalars(select(Registration).where(Registration.event_id == ev.id, Registration.status == "active")
                      .order_by(Registration.created_at)).all()
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(["回执码", "称呼", "联系方式(脱敏)", "报名时间", "签到时间", "提醒"])
    for r in regs:
        chk = db.scalar(select(Checkin.checked_in_at).where(Checkin.registration_id == r.id))
        w.writerow([r.receipt_code, r.alias, r.contact_masked, iso(r.created_at), iso(chk) or "", "是" if r.remind_opt_in else "否"])
    w.writerow([])
    w.writerow([f"仅限活动「{ev.title}」签到使用；导出已记录审计（{p.actor}，原因：{reason}）；请勿转作他用，活动结束 {ev.retention_days} 天内删除。"])
    data = buf.getvalue().encode("utf-8")
    audit(db, p, ev, "registration.export", f"rows={len(regs)} reason={reason}", request)
    db.commit()
    fn = f"{ev.slug}-registrations.csv"
    return Response(data, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{fn}"', "X-Content-SHA256": hashlib.sha256(data).hexdigest(), "Cache-Control": "no-store"})


@router.get("/events/{event_id}/audit", summary="Audit log of this event")
def audit_log(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    rows = db.scalars(select(AuditLog).where(AuditLog.event_id == ev.id).order_by(AuditLog.at.desc()).limit(200)).all()
    return {"items": [{"at": iso(a.at), "actor": a.actor, "action": a.action, "detail": a.detail, "request_id": a.request_id} for a in rows]}


@router.post("/events/{event_id}/purge", summary="Run retention purge for this event if its retention period has passed")
def purge(event_id: str, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from datetime import timedelta

    from ..worker import purge_event
    ev = get_event(db, p.space.id, event_id)
    now = now_for(db, p.space.id)
    end = public_view_fields(ev)["end_at"] if ev.published_snapshot else ev.end_at
    until = end + timedelta(days=ev.retention_days)
    if now < until:
        raise Conflict(f"未到清理时间：活动结束后 {ev.retention_days} 天（{iso(until)}）自动清理", code="CONFLICT",
                       details={"retention_until": iso(until)})
    n = purge_event(db, ev, now)
    audit(db, p, ev, "registration.purge", f"purged={n}", request)
    db.commit()
    return {"purged": n, "retention_until": iso(until)}


# ---- check-in & archives --------------------------------------------------------

@router.post("/events/{event_id}/checkins", summary="Idempotent check-in by registration id or receipt code")
def checkin(event_id: str, body: CheckinIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    if body.registration_id:
        r = _reg(db, ev, body.registration_id)
    elif body.receipt_code:
        r = db.scalar(select(Registration).where(Registration.event_id == ev.id, Registration.receipt_code == body.receipt_code.strip().upper()))
        if r is None:
            raise NotFound("回执码不存在（仅限本活动）")
    else:
        raise ValidationFailed("需要 registration_id 或 receipt_code", details={"registration_id": "required"})
    if r.status != "active":
        raise Conflict("该报名已取消或已删除，不能签到", code="NOT_ACTIVE")
    existing = db.scalar(select(Checkin).where(Checkin.registration_id == r.id))
    created = existing is None
    if created:
        existing = Checkin(event_id=ev.id, registration_id=r.id, method="code" if body.receipt_code else "list", checked_in_at=now_for(db, p.space.id))
        db.add(existing)
        db.commit()
    return {"registration_id": r.id, "alias": r.alias, "checked_in_at": iso(existing.checked_in_at), "method": existing.method, "created": created}


@router.get("/events/{event_id}/checkins")
def list_checkins(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    rows = db.execute(select(Checkin, Registration.alias).join(Registration, Registration.id == Checkin.registration_id)
                      .where(Checkin.event_id == ev.id).order_by(Checkin.checked_in_at)).all()
    return {"items": [{"registration_id": c.registration_id, "alias": a, "checked_in_at": iso(c.checked_in_at), "method": c.method, "created": False} for c, a in rows]}


@router.delete("/events/{event_id}/checkins/{rid}")
def undo_checkin(event_id: str, rid: str, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    c = db.scalar(select(Checkin).where(Checkin.event_id == ev.id, Checkin.registration_id == rid))
    if c is None:
        raise NotFound("未签到")
    db.delete(c)
    audit(db, p, ev, "checkin.undo", rid, request)
    db.commit()
    return {"removed": True}


AUDIO_SIGS = [(b"RIFF", 8, b"WAVE", "audio/wav"), (b"ID3", None, None, "audio/mpeg"), (b"\xff\xfb", None, None, "audio/mpeg"),
              (b"\xff\xf3", None, None, "audio/mpeg"), (b"OggS", None, None, "audio/ogg"), (b"fLaC", None, None, "audio/flac")]


def sniff_audio(head: bytes) -> Optional[str]:
    for sig, off, sig2, mime in AUDIO_SIGS:
        if head.startswith(sig) and (off is None or head[off:off + len(sig2)] == sig2):
            return mime
    if head[4:8] == b"ftyp" and head[8:12] in (b"M4A ", b"mp42", b"isom", b"M4B "):
        return "audio/mp4"
    return None


def wav_duration_ms(data: bytes) -> Optional[int]:
    try:
        if data[:4] != b"RIFF":
            return None
        i = 12
        rate = ch = bits = None
        while i < len(data) - 8:
            cid, size = data[i:i + 4], struct.unpack("<I", data[i + 4:i + 8])[0]
            if cid == b"fmt ":
                ch, rate = struct.unpack("<HI", data[i + 10:i + 16])
                bits = struct.unpack("<H", data[i + 22:i + 24])[0]
            if cid == b"data" and rate:
                return int(size / (rate * ch * bits / 8) * 1000)
            i += 8 + size + (size & 1)
    except struct.error:
        return None
    return None


@router.post("/events/{event_id}/archives", status_code=201, summary="Upload one archived sound/work file (type sniffed, size-limited)")
async def upload_archive(event_id: str, request: Request, category: str = Form(..., min_length=1, max_length=20), file: UploadFile = File(...),
                         p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError(f"文件超过 {limit // 1024 // 1024} MB", code="TOO_LARGE", status=413)
    mime = sniff_audio(data[:16])
    if mime is None:
        raise AppError("仅接受真实音频文件（WAV/MP3/OGG/FLAC/M4A），按文件内容判断而非扩展名", code="UNSUPPORTED_MEDIA", status=415)
    digest = hashlib.sha256(data).hexdigest()
    d = get_settings().files_dir / ev.id / "archives"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{digest[:16]}.bin"
    path.write_bytes(data)
    name = (file.filename or "audio").replace("/", "_")[-100:]
    a = Archive(event_id=ev.id, category=category.strip(), filename=name, path=str(path), mime=mime, size=len(data), sha256=digest,
                duration_ms=wav_duration_ms(data) if mime == "audio/wav" else None, created_at=now_for(db, p.space.id))
    db.add(a)
    db.commit()
    return serialize_archive(a)


def serialize_archive(a: Archive) -> dict:
    return {"id": a.id, "category": a.category, "filename": a.filename, "size": a.size, "sha256": a.sha256, "duration_ms": a.duration_ms,
            "created_at": iso(a.created_at)}


@router.get("/events/{event_id}/archives")
def list_archives(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    rows = db.scalars(select(Archive).where(Archive.event_id == ev.id).order_by(Archive.created_at.desc())).all()
    cats = db.execute(select(Archive.category, func.count()).where(Archive.event_id == ev.id).group_by(Archive.category)).all()
    return {"items": [serialize_archive(a) for a in rows], "by_category": [{"category": c, "count": n} for c, n in cats]}


# ---- notifications ---------------------------------------------------------------

def serialize_outbox(o: MessageOutbox, alias: str) -> dict:
    return {"id": o.id, "kind": o.kind, "schedule_version": o.schedule_version, "registration_id": o.registration_id, "registration_alias": alias,
            "recipient_masked": o.recipient_masked, "channel": o.channel, "provider": o.provider, "sandbox": o.provider != "smtp",
            "status": o.status, "due_at": iso(o.due_at), "attempts": o.attempts, "next_attempt_at": iso(o.next_attempt_at),
            "last_error": o.last_error, "message_id": o.message_id, "provider_message_id": o.provider_message_id,
            "accepted_at": iso(o.accepted_at), "delivered_at": iso(o.delivered_at), "created_at": iso(o.created_at),
            "body_preview": o.body[:160]}


STATUSES = ("queued", "sending", "retry", "accepted", "delivered", "failed", "dead", "superseded", "cancelled", "skipped")


def kind_stats(db: Session, ev: Event, kind: str) -> dict:
    rows = db.execute(select(MessageOutbox.status, func.count()).where(MessageOutbox.event_id == ev.id, MessageOutbox.kind == kind)
                      .group_by(MessageOutbox.status)).all()
    out = {s: 0 for s in STATUSES}
    out.update(dict(rows))
    out["total"] = sum(n for _, n in rows)
    out["unique_targets"] = db.scalar(select(func.count(func.distinct(MessageOutbox.registration_id))).where(
        MessageOutbox.event_id == ev.id, MessageOutbox.kind == kind, MessageOutbox.status.not_in(("superseded", "cancelled")))) or 0
    return out


@router.get("/events/{event_id}/notifications", tags=["notifications"], summary="Outbox with per-kind stats (queued/accepted/delivered separated)")
def notifications(event_id: str, kind: str = "", status: str = "", page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                  p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    stmt = select(MessageOutbox, Registration.alias).join(Registration, Registration.id == MessageOutbox.registration_id).where(MessageOutbox.event_id == ev.id)
    if kind:
        stmt = stmt.where(MessageOutbox.kind == kind)
    if status:
        stmt = stmt.where(MessageOutbox.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(MessageOutbox.created_at.desc(), MessageOutbox.id).offset((page - 1) * page_size).limit(page_size)).all()
    from ..clock import reminder_due
    from .. import clock as clk
    pv = public_view_fields(ev) if ev.published_snapshot else {"start_at": ev.start_at}
    _, preview = notify.reminder_text(ev) if ev.published_snapshot else ("", "")
    return {"items": [serialize_outbox(o, a) for o, a in rows], "total": total,
            "stats": {"confirmation": kind_stats(db, ev, "confirmation"), "reminder": kind_stats(db, ev, "reminder")},
            "reminder_due_at": iso(reminder_due(pv["start_at"], ev.timezone)), "reminders_enabled": ev.reminders_enabled,
            "reminder_preview": preview, "now": iso(clk.now_for(db, ev.space_id))}


@router.get("/events/{event_id}/notifications/{nid}/receipts", tags=["notifications"])
def receipts(event_id: str, nid: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    o = db.get(MessageOutbox, nid)
    if o is None or o.event_id != ev.id:
        raise NotFound("通知不存在")
    rows = db.scalars(select(Receipt).where(Receipt.outbox_id == o.id).order_by(Receipt.at)).all()
    return {"items": [{"kind": r.kind, "provider": r.provider, "provider_ref": r.provider_ref, "detail": r.detail, "at": iso(r.at)} for r in rows]}


@router.post("/events/{event_id}/notifications/{nid}/retry", tags=["notifications"], summary="Manually requeue a dead notification")
def retry(event_id: str, nid: str, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    o = db.get(MessageOutbox, nid)
    if o is None or o.event_id != ev.id:
        raise NotFound("通知不存在")
    if o.status not in ("dead", "failed"):
        raise Conflict(f"状态为 {o.status}，只有失败队列中的通知可以手动重试", code="CONFLICT")
    o.status, o.attempts, o.next_attempt_at, o.max_attempts = "retry", 0, None, 5
    audit(db, p, ev, "notification.retry", o.id, request)
    db.commit()
    alias = db.scalar(select(Registration.alias).where(Registration.id == o.registration_id)) or ""
    return serialize_outbox(o, alias)


# ---- report ------------------------------------------------------------------------

def report_payload(db: Session, ev: Event) -> dict:
    from ..services import materials
    rep = build_report(db, ev)
    m = materials.latest(db, ev.id, "report_pdf")
    rep["pdf"] = materials.serialize_material(m, "") if m else None
    return rep


@router.get("/events/{event_id}/report", tags=["report"], summary="One-page summary computed from data")
def report(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return report_payload(db, get_event(db, p.space.id, event_id))


@router.put("/events/{event_id}/report", tags=["report"], summary="Edit review text and next actions")
def save_report(event_id: str, body: ReportIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    ev.review_text = body.review_text
    ev.next_actions = [a.model_dump() for a in body.next_actions]
    audit(db, p, ev, "report.save", f"actions={len(body.next_actions)}", request)
    db.commit()
    return report_payload(db, ev)


@router.post("/events/{event_id}/report/pdf", status_code=202, tags=["report"],
             summary="Render the one-page PDF (async); with the model as engine, writes the review/suggestions first")
def report_pdf(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..config import get_settings, resolve_engine
    ev = get_event(db, p.space.id, event_id)
    ai = resolve_engine(get_settings().engine_default) == "llm"
    if ai:
        jobsvc.count_llm_call(db, p.space)
    job = jobsvc.create_job(db, p.space.id, ev.id, "report.pdf", {"ai": ai})
    db.commit()
    return jobsvc.serialize_job(job)


@router.post("/events/{event_id}/report/generate", status_code=202, tags=["report"],
             summary="Write the review and suggestions with the model from aggregate numbers only (async job)")
def report_generate(event_id: str, body: SummaryGenerateIn, request: Request, p: Principal = Depends(principal),
                    db: Session = Depends(get_db)):
    from ..models import Job
    from ..services import llm
    ev = get_event(db, p.space.id, event_id)
    st = llm.status(probe=False, db=db)
    if st["status"] == "unconfigured":
        from ..errors import Unconfigured
        raise Unconfigured(st["detail"], code="UNCONFIGURED")
    pending = db.scalar(select(Job).where(Job.event_id == ev.id, Job.kind == "summary.generate",
                                          Job.status.in_(("queued", "running"))).limit(1))
    if pending is not None:
        return jobsvc.serialize_job(pending)
    jobsvc.count_llm_call(db, p.space)
    job = jobsvc.create_job(db, p.space.id, ev.id, "summary.generate", {"instructions": body.instructions})
    audit(db, p, ev, "summary.generate", "llm", request)
    db.commit()
    return jobsvc.serialize_job(job)
