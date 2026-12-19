"""Public (anonymous) endpoints. They expose only the published snapshot, the
remaining seat count and aggregated statistics — never names or contacts."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy.orm import Session

from ..clock import iso, now_for
from ..config import get_settings
from ..db import get_db
from ..errors import NotFound
from ..ratelimit import check
from ..schemas import CancelIn, RegistrationIn
from ..services import materials, registration as regsvc
from ..services.events import CONSENT_VERSION, consent_text, effective_status, fields_hash, public_view_fields
from ..services.render import render_report_pdf
from ..services.report import build_report

router = APIRouter(prefix="/public", tags=["public"])


def ip(request: Request) -> str:
    return request.client.host if request.client else "-"


@router.get("/events/{slug}", summary="Published event info + remaining seats")
def public_event(slug: str, db: Session = Depends(get_db)):
    ev = regsvc.get_public_event(db, slug)
    now = now_for(db, ev.space_id)
    pv = public_view_fields(ev)
    status = effective_status(ev, now)
    remaining = max(0, pv["capacity"] - ev.seats_taken)
    reason = None
    if status == "closed":
        reason = "deadline"
    elif status in ("ended", "cancelled"):
        reason = status
    elif remaining == 0:
        reason = "full"
    poster = materials.latest(db, ev.id, "poster_png")
    has_poster = poster is not None and poster.fields_hash == fields_hash(ev, ev.published_snapshot)
    from ..clock import local, reminder_due
    rd = local(reminder_due(pv["start_at"], ev.timezone), ev.timezone)
    return {
        "slug": ev.slug, "title": pv["title"], "subtitle": pv["subtitle"], "start_at": iso(pv["start_at"]), "end_at": iso(pv["end_at"]),
        "timezone": ev.timezone, "checkin_time": pv["checkin_time"], "location": pv["location"], "meet_point": pv["meet_point"],
        "fee_cents": pv["fee_cents"], "capacity": pv["capacity"], "remaining": remaining, "status": status,
        "registration_open": reason is None, "closed_reason": reason, "registration_deadline": iso(pv["registration_deadline"]),
        "consent_text": consent_text(ev), "consent_version": CONSENT_VERSION,
        "reminder_text": f"活动前一天 14:00 发送集合提醒（{rd.month}月{rd.day}日 14:00）",
        "schedule_version": ev.schedule_version,
        "poster_url": f"/api/v1/public/events/{ev.slug}/poster.png" if has_poster else None,
    }


@router.post("/events/{slug}/registrations", status_code=201, summary="Register (requires Idempotency-Key header)")
def register(slug: str, body: RegistrationIn, request: Request, db: Session = Depends(get_db),
             idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    check(f"reg:{ip(request)}:{slug}", get_settings().register_rate_per_min, 60)
    code, payload = regsvc.register(db, slug, body.model_dump(), idempotency_key)
    db.commit()
    return JSONResponse(payload, status_code=200 if payload.get("idempotent_replay") else code)


@router.post("/events/{slug}/cancel", summary="Cancel own registration with the cancel token from the receipt")
def cancel(slug: str, body: CancelIn, request: Request, db: Session = Depends(get_db)):
    check(f"cancel:{ip(request)}", 30, 60)
    ev = regsvc.get_public_event(db, slug)
    reg = regsvc.find_by_token(db, ev, body.cancel_token)
    out = regsvc.cancel(db, ev, reg, now_for(db, ev.space_id), "本人")
    db.commit()
    return out


@router.post("/events/{slug}/receipt", summary="Look up own receipt with the cancel token")
def receipt(slug: str, body: CancelIn, request: Request, db: Session = Depends(get_db)):
    check(f"receipt:{ip(request)}", 60, 60)
    ev = regsvc.get_public_event(db, slug)
    reg = regsvc.find_by_token(db, ev, body.cancel_token)
    return regsvc.receipt(ev, reg)


def _public_report(db: Session, slug: str) -> dict:
    ev = regsvc.get_public_event(db, slug)
    rep = build_report(db, ev)
    rep["next_actions"] = []  # internal planning, not public
    rep["pdf"] = None
    # only who wrote it; model traces and failure reasons stay on the organiser side
    rep["summary_source"] = {k: rep["summary_source"][k] for k in ("engine", "label")}
    return rep


@router.get("/events/{slug}/summary", summary="Aggregated public summary (no names, no contacts)")
def summary(slug: str, db: Session = Depends(get_db)):
    return _public_report(db, slug)


@router.get("/events/{slug}/summary.pdf", summary="Public one-page summary PDF (aggregates only)")
def summary_pdf(slug: str, request: Request, db: Session = Depends(get_db)):
    check(f"pdf:{ip(request)}", 20, 60)
    rep = _public_report(db, slug)
    data = render_report_pdf(rep)
    import hashlib
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{slug}-summary.pdf"', "X-Content-SHA256": hashlib.sha256(data).hexdigest()})


@router.get("/events/{slug}/poster.png", summary="Published poster PNG")
def poster(slug: str, db: Session = Depends(get_db)):
    ev = regsvc.get_public_event(db, slug)
    m = materials.latest(db, ev.id, "poster_png")
    if m is None or m.fields_hash != fields_hash(ev, ev.published_snapshot) or not Path(m.path).is_file():
        raise NotFound("海报尚未按当前发布版本生成")
    return FileResponse(m.path, media_type="image/png", filename=m.filename, headers={"X-Content-SHA256": m.sha256})
