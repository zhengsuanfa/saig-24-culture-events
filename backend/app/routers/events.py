from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import iso, now_for
from ..db import get_db
from ..deps import Principal, principal
from ..errors import Conflict, NotFound, ValidationFailed
from ..models import AuditLog, Event, Material, MessageOutbox, Revision, Task
from ..config import get_settings, resolve_engine
from ..schemas import CopyGenerateIn, CopyIn, EventIn, EventPatch, PlanGenerateIn, PlanSaveIn, PrepToggleIn
from ..services import jobs as jobsvc
from ..services import llm, materials, notify, planner
from ..services.events import (create_event, fields_hash, get_event, pending_changes, schedule_changed, serialize_event,
                               snapshot, validate_times)

router = APIRouter(tags=["events"])


def audit(db: Session, p: Principal, ev: Optional[Event], action: str, detail: str, request: Request) -> None:
    db.add(AuditLog(space_id=p.space.id, event_id=ev.id if ev else None, actor=p.actor, action=action, detail=detail,
                    request_id=getattr(request.state, "request_id", ""), at=now_for(db, p.space.id)))


@router.get("/events", summary="List events of my space")
def list_events(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    evs = db.scalars(select(Event).where(Event.space_id == p.space.id).order_by(Event.created_at.desc())).all()
    return [serialize_event(db, e) for e in evs]


@router.post("/events", status_code=201, summary="Create an event (draft)")
def create(body: EventIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = create_event(db, p.space, body.model_dump(), slug_hint="event")
    audit(db, p, ev, "event.create", ev.title, request)
    db.commit()
    return serialize_event(db, ev)


@router.get("/events/{event_id}")
def get_one(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return serialize_event(db, get_event(db, p.space.id, event_id))


@router.patch("/events/{event_id}", summary="Edit draft fields; published events then need re-publishing")
def patch(event_id: str, body: EventPatch, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    data = body.model_dump(exclude_unset=True)
    now = now_for(db, p.space.id)
    if "reminders_enabled" in data:
        en = bool(data.pop("reminders_enabled"))
        if en != ev.reminders_enabled:
            ev.reminders_enabled = en
            if en:
                db.query(MessageOutbox).filter(MessageOutbox.event_id == ev.id, MessageOutbox.kind == "reminder",
                                               MessageOutbox.status == "cancelled", MessageOutbox.last_error == "组织者关闭了自动提醒",
                                               MessageOutbox.schedule_version == ev.schedule_version).update({"status": "queued", "last_error": None})
                if ev.published_snapshot:
                    notify.schedule_reminders_all(db, ev, now)
            else:
                notify.cancel_pending_reminders(db, ev, now)
            audit(db, p, ev, "reminders.toggle", "on" if en else "off", request)
    if data.get("capacity") is not None and data["capacity"] < ev.seats_taken:
        raise ValidationFailed("名额不能少于已报名人数", details={"capacity": f"已报名 {ev.seats_taken} 人"})
    start = data.get("start_at", ev.start_at)
    end = data.get("end_at", ev.end_at)
    if "start_at" in data and "end_at" not in data:
        end = start + (ev.end_at - ev.start_at)  # keep duration when only the start moves
        data["end_at"] = end
    validate_times(start, end, data.get("registration_deadline", ev.registration_deadline), data.get("checkin_time", ev.checkin_time), ev.timezone)
    if "checkin_time" not in data and "start_at" in data and ev.checkin_time:
        shift = start - ev.start_at
        from datetime import datetime as _dt
        h, m = map(int, ev.checkin_time.split(":"))
        moved = (_dt(2000, 1, 1, h, m) + shift)
        data["checkin_time"] = f"{moved:%H:%M}"
    for k, v in data.items():
        setattr(ev, k, v)
    ev.updated_at = now
    db.flush()
    if data:
        audit(db, p, ev, "event.update", ",".join(sorted(data)), request)
    db.commit()
    return serialize_event(db, ev)


@router.post("/events/{event_id}/duplicate", status_code=201, summary="Copy an event as a new draft (no registrations copied)")
def duplicate(event_id: str, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    src = get_event(db, p.space.id, event_id)
    fields = {k: getattr(src, k) for k in ("title", "subtitle", "theme", "start_at", "end_at", "timezone", "checkin_time", "location",
                                           "meet_point", "fee_cents", "capacity", "budget_cents", "equipment", "owners",
                                           "registration_deadline", "retention_days", "archive_categories")}
    ev = create_event(db, p.space, fields, slug_hint="copy")
    rev = db.scalar(select(Revision).where(Revision.event_id == src.id).order_by(Revision.no.desc()).limit(1))
    if rev:
        plan, validation = planner.validate_plan(rev.plan, ev)
        jobsvc.save_revision(db, ev, plan, validation, rev.source, rev.model, f"复制自 {src.slug} 第 {rev.no} 版")
    audit(db, p, ev, "event.duplicate", f"from {src.id}", request)
    db.commit()
    return serialize_event(db, ev)


@router.post("/events/{event_id}/publish", summary="Publish / re-publish; voids old reminders on schedule change")
def publish(event_id: str, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    now = now_for(db, p.space.id)
    if ev.status == "cancelled":
        raise Conflict("活动已取消", code="CLOSED")
    if not db.scalar(select(Revision.id).where(Revision.event_id == ev.id)):
        raise Conflict("请先生成并保存策划案再发布", code="CONFLICT")
    first = ev.published_snapshot is None
    changed = (not first) and schedule_changed(ev)
    if not first and not pending_changes(ev):
        superseded = scheduled = 0
    else:
        if changed:
            ev.schedule_version += 1
        ev.published_snapshot = snapshot(ev)
        ev.published_version = (ev.published_version or 0) + 1
        ev.status = "published"
        superseded = notify.supersede_old(db, ev, now) if changed else 0
        scheduled = notify.schedule_reminders_all(db, ev, now)
    job = jobsvc.create_job(db, p.space.id, ev.id, "materials.generate", {"source": "published"})
    copy_job = jobsvc.queue_ai_copy(db, p.space, ev, "publish")  # model copy + poster lines when SAIG is the engine
    audit(db, p, ev, "event.publish", f"v{ev.published_version} schedule_v{ev.schedule_version} superseded={superseded}"
          + (" ai_copy" if copy_job else ""), request)
    db.commit()
    return {"event": serialize_event(db, ev), "superseded": superseded, "scheduled": scheduled, "materials_job": jobsvc.serialize_job(job),
            "copy_job": jobsvc.serialize_job(copy_job) if copy_job else None}


# ---- plan ----------------------------------------------------------------------

def serialize_revision(rev: Revision, full: bool = True, tasks: Optional[dict] = None) -> dict:
    out = {"id": rev.id, "no": rev.no, "source": rev.source, "engine_label": jobsvc.engine_label(rev), "model": rev.model,
           "note": rev.note, "created_at": iso(rev.created_at)}
    if full:
        plan = dict(rev.plan)
        if tasks is not None:
            plan["prep"] = [dict(pr, done=tasks.get(pr["id"], pr["done"])) for pr in plan["prep"]]
        out.update(plan=plan, validation=rev.validation, llm=rev.meta)
    else:
        out["ok"] = bool(rev.validation.get("ok"))
    return out


def current_revision(db: Session, ev: Event) -> Optional[Revision]:
    return db.scalar(select(Revision).where(Revision.event_id == ev.id).order_by(Revision.no.desc()).limit(1))


def task_state(db: Session, ev: Event) -> dict:
    return {t.id.split(":", 1)[1]: t.done for t in db.scalars(select(Task).where(Task.event_id == ev.id)).all()}


@router.get("/events/{event_id}/plan", summary="Current plan revision, history and engine status")
def get_plan(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    rev = current_revision(db, ev)
    revs = db.scalars(select(Revision).where(Revision.event_id == ev.id).order_by(Revision.no.desc())).all()
    # re-validate against the *current* event fields (e.g. time moved → timeline outside window)
    cur = None
    if rev:
        cur = serialize_revision(rev, tasks=task_state(db, ev))
        _, live = planner.validate_plan(rev.plan, ev)
        plan_now, _ = planner.validate_plan(rev.plan, ev)
        if plan_now:
            cur["plan"]["checks"] = plan_now["checks"]
        cur["validation"] = live
    return {"revision": cur, "revisions": [serialize_revision(r, full=False) for r in revs],
            "engines": {"rules": {"status": "ok", "detail": "规则引擎（离线，非大模型），模型不可用时的降级方案"}, "llm": llm.status(db=db),
                        "default": resolve_engine(get_settings().engine_default)}}


@router.post("/events/{event_id}/plan", status_code=202, summary="Generate a plan (async job). engine=rules|llm")
def generate_plan(event_id: str, body: PlanGenerateIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    if body.engine == "llm":
        st = llm.status(probe=False, db=db)
        if st["status"] == "unconfigured":
            from ..errors import Unconfigured
            raise Unconfigured(st["detail"] + "；可先使用规则引擎", code="UNCONFIGURED")
        jobsvc.count_llm_call(db, p.space)
    job = jobsvc.create_job(db, p.space.id, ev.id, "plan.generate", {"engine": body.engine, "instructions": body.instructions,
                                                                   "fallback_rules": body.fallback_rules})
    audit(db, p, ev, "plan.generate", body.engine, request)
    db.commit()
    return jobsvc.serialize_job(job)


@router.put("/events/{event_id}/plan", summary="Save an edited plan as a new revision (validated)")
def save_plan(event_id: str, body: PlanSaveIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    plan, validation = planner.validate_plan(body.plan.model_dump(), ev)
    if plan is None:
        raise ValidationFailed("方案结构不合法", details=validation)
    rev = jobsvc.save_revision(db, ev, plan, validation, "manual", None, body.note or "人工编辑")
    audit(db, p, ev, "plan.save", f"rev {rev.no}", request)
    db.commit()
    return serialize_revision(rev, tasks=task_state(db, ev))


@router.post("/events/{event_id}/plan/revisions/{no}/restore", summary="Restore an old revision as a new revision")
def restore(event_id: str, no: int, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    old = db.scalar(select(Revision).where(Revision.event_id == ev.id, Revision.no == no))
    if old is None:
        raise NotFound("版本不存在")
    plan, validation = planner.validate_plan(old.plan, ev)
    rev = jobsvc.save_revision(db, ev, plan, validation, old.source, old.model, f"恢复自第 {no} 版")
    audit(db, p, ev, "plan.restore", f"{no}->{rev.no}", request)
    db.commit()
    return serialize_revision(rev, tasks=task_state(db, ev))


@router.patch("/events/{event_id}/plan/prep/{prep_id}", summary="Tick a preparation item")
def toggle_prep(event_id: str, prep_id: str, body: PrepToggleIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    t = db.get(Task, f"{ev.id}:{prep_id}")
    if t is None:
        raise NotFound("准备事项不存在")
    t.done = body.done
    db.commit()
    rev = current_revision(db, ev)
    return serialize_revision(rev, tasks=task_state(db, ev))


@router.post("/events/{event_id}/plan/pdf", status_code=202, summary="Export the current plan as PDF (async)")
def plan_pdf(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    if current_revision(db, ev) is None:
        raise Conflict("尚未生成策划案", code="CONFLICT")
    job = jobsvc.create_job(db, p.space.id, ev.id, "plan.pdf", {})
    db.commit()
    return jobsvc.serialize_job(job)


# ---- materials -------------------------------------------------------------------

def materials_payload(db: Session, ev: Event) -> dict:
    cur = fields_hash(ev)
    items = []
    for kind in ("poster_png", "poster_pdf", "qr_png", "plan_pdf", "report_pdf"):
        m = materials.latest(db, ev.id, kind)
        if m:
            items.append(materials.serialize_material(m, cur))
    stale = any(i["stale"] for i in items) or not any(i["kind"] == "poster_png" for i in items)
    from ..models import Job
    lj = db.scalar(select(Job).where(Job.event_id == ev.id, Job.kind == "materials.generate").order_by(Job.created_at.desc()).limit(1))
    last_job = {"id": lj.id, "status": lj.status, "error": lj.error, "created_at": iso(lj.created_at)} if lj else None
    cj = db.scalar(select(Job).where(Job.event_id == ev.id, Job.kind == "copy.generate").order_by(Job.created_at.desc()).limit(1))
    copy_job = {"id": cj.id, "status": cj.status, "error": cj.error, "created_at": iso(cj.created_at),
                "auto": (cj.params or {}).get("auto")} if cj else None
    return {"items": items, "last_job": last_job, "copy_job": copy_job, "copy": {"wechat": ev.copy_wechat, "moments": ev.copy_moments,
                                     "source": materials.copy_label(ev), "engine": "manual" if ev.copy_edited else (ev.copy_source or "rules"),
                                     "edited": ev.copy_edited, "llm": ev.copy_meta if ev.copy_source == "llm" else None},
            "stale": stale, "register_url": materials.register_url(ev.slug)}


@router.post("/events/{event_id}/copy", status_code=202, summary="Generate WeChat/Moments copy with the model (async job)")
def gen_copy(event_id: str, body: CopyGenerateIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    st = llm.status(probe=False, db=db)
    if st["status"] == "unconfigured":
        from ..errors import Unconfigured
        raise Unconfigured(st["detail"], code="UNCONFIGURED")
    jobsvc.count_llm_call(db, p.space)
    job = jobsvc.create_job(db, p.space.id, ev.id, "copy.generate", {"engine": body.engine, "instructions": body.instructions})
    audit(db, p, ev, "copy.generate", body.engine, request)
    db.commit()
    return jobsvc.serialize_job(job)


@router.get("/events/{event_id}/materials", summary="Copy texts and latest poster/QR files")
def get_materials(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return materials_payload(db, get_event(db, p.space.id, event_id))


@router.post("/events/{event_id}/materials", status_code=202, summary="(Re)generate copy, poster PNG/PDF and QR (async)")
def gen_materials(event_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    job = jobsvc.create_job(db, p.space.id, ev.id, "materials.generate", {"source": "draft"})
    copy_job = jobsvc.queue_ai_copy(db, p.space, ev, "materials")
    db.commit()
    return {**jobsvc.serialize_job(job), "copy_job": jobsvc.serialize_job(copy_job) if copy_job else None}


@router.put("/events/{event_id}/materials/copy", summary="Save edited copy (must still state time/place/fee/capacity)")
def save_copy(event_id: str, body: CopyIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    missing = materials.copy_missing(ev, materials.draft_view(ev), body.text, body.channel)
    if missing:
        label = {"date": "日期", "time": "开始时间", "location": "地点", "capacity": "人数", "fee": "费用"}
        raise ValidationFailed("文案缺少与海报/报名页一致的关键信息：" + "、".join(label[m] for m in missing),
                               details={"missing": missing, "expected": materials.copy_facts(ev, materials.draft_view(ev))})
    if body.channel == "wechat":
        ev.copy_wechat = body.text
    else:
        ev.copy_moments = body.text
    ev.copy_edited = True
    audit(db, p, ev, "copy.save", body.channel, request)
    db.commit()
    return materials_payload(db, ev)


@router.get("/events/{event_id}/materials/{material_id}/download", summary="Download real bytes with filename and SHA-256")
def download(event_id: str, material_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    ev = get_event(db, p.space.id, event_id)
    m = db.get(Material, material_id)
    if m is None or m.event_id != ev.id or not Path(m.path).is_file():
        raise NotFound("文件不存在")
    return FileResponse(m.path, media_type=m.mime, filename=m.filename, headers={"X-Content-SHA256": m.sha256, "Cache-Control": "no-store"})
