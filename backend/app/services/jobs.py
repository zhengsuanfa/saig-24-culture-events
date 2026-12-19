"""Durable jobs (/jobs/:id). Created by the API, executed by the worker process.
Heavy work (LLM call, rendering) runs outside DB transactions."""
from __future__ import annotations

import traceback
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..clock import fmt_range, iso, now_for
from ..db import session_scope, utcnow
from ..errors import AppError, Forbidden, NotFound
from ..models import Event, Job, Revision, Space, Summary, Task
from . import llm, materials, planner, render
from .report import build_report

LLM_JOB_LIMIT = 1


def create_job(db: Session, space_id: str, event_id: Optional[str], kind: str, params: dict) -> Job:
    j = Job(space_id=space_id, event_id=event_id, kind=kind, params=params, status="queued", progress=0)
    db.add(j)
    db.flush()
    return j


def serialize_job(j: Job) -> dict:
    return {"id": j.id, "kind": j.kind, "status": j.status, "progress": j.progress, "result": j.result, "error": j.error,
            "attempts": j.attempts, "created_at": iso(j.created_at), "finished_at": iso(j.finished_at)}


def get_job(db: Session, space_id: str, job_id: str) -> Job:
    j = db.get(Job, job_id)
    if j is None or j.space_id != space_id:
        raise NotFound("任务不存在")
    return j


# ---- revision persistence ----------------------------------------------------

def save_revision(db: Session, ev: Event, plan: dict, validation: dict, source: str, model: Optional[str], note: str,
                  meta: Optional[dict] = None) -> Revision:
    last = db.scalar(select(Revision.no).where(Revision.event_id == ev.id).order_by(Revision.no.desc()).limit(1)) or 0
    rev = Revision(event_id=ev.id, no=last + 1, source=source, model=model, note=note, plan=plan, validation=validation,
                   meta=meta, created_at=now_for(db, ev.space_id))
    db.add(rev)
    db.query(Task).filter(Task.event_id == ev.id).delete()
    for p in plan["prep"]:
        db.add(Task(id=f"{ev.id}:{p['id']}", event_id=ev.id, revision_no=rev.no, title=p["title"], owner=p["owner"],
                    due=p.get("due", ""), done=bool(p.get("done"))))
    db.flush()
    return rev


ENGINE_LABEL = {"rules": "规则引擎（离线，非大模型）", "manual": "人工编辑"}


def engine_label(rev: Revision) -> str:
    if rev.source == "llm":
        return f"模型生成 · {rev.model}"
    if rev.source == "rules" and (rev.meta or {}).get("fallback_from") == "llm":
        return "规则引擎（模型失败后降级）"
    return ENGINE_LABEL.get(rev.source, rev.source)


# ---- execution ---------------------------------------------------------------

def _run_plan(job: Job) -> dict:
    engine = job.params.get("engine", "rules")
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        db.expunge(ev)
    instructions = job.params.get("instructions", "")
    meta, note, source, model = None, instructions[:200], engine, None
    if engine == "rules":
        raw = planner.rules_plan(ev)
    else:
        try:
            raw, trace = llm.chat_json(llm.plan_messages(ev, instructions), validate=planner.llm_validator(ev),
                                       purpose="plan", space_id=job.space_id)
            meta, model = trace.as_dict(), trace.model
        except AppError as e:
            if not job.params.get("fallback_rules"):
                raise
            # explicit, labelled degradation — never presented as model output
            raw, source = planner.rules_plan(ev), "rules"
            meta = {"fallback_from": "llm", "fallback_reason": {"code": e.code, "message": e.message[:300]},
                    "llm": (e.details or {}).get("llm") if isinstance(e.details, dict) else None}
            note = f"模型失败已降级规则引擎：{e.code}"
    plan, validation = planner.validate_plan(raw, ev)
    if plan is None:
        raise AppError("生成结果未通过结构化校验：" + "；".join(validation["errors"][:5]), code="LLM_INVALID_OUTPUT", status=502,
                       details=validation)
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        rev = save_revision(db, ev, plan, validation, source, model, note, meta)
        return {"revision_no": rev.no, "ok": validation["ok"], "errors": validation["errors"], "warnings": validation["warnings"],
                "engine_label": engine_label(rev), "llm": meta}


def _run_materials(job: Job) -> dict:
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        db.expunge(ev)
    out = materials.render_materials(ev, job.params.get("source", "draft"))
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        ids = materials.save_rendered(db, ev, out, now_for(db, ev.space_id))
        return {"materials": ids, "register_url": out["info"]["register_url"], "texts": out["texts"]}


def _run_report_pdf(job: Job) -> dict:
    """params.ai: write the review/suggestions with the model first when the current numbers have no AI summary yet;
    if the model fails the PDF is still produced from the rules template and says so (summary_source.label)."""
    ai_error = None
    if job.params.get("ai"):
        with session_scope() as db:
            ev = db.get(Event, job.event_id)
            fresh = build_report(db, ev)["summary_source"]["engine"] == "llm"
        if not fresh:
            try:
                generate_ai_summary(job)
            except Exception as e:  # noqa: BLE001 — recorded on the event; the PDF falls back to the labelled template
                ai_error = getattr(e, "message", None) or str(e)
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        rep = build_report(db, ev)
    pdf = render.render_report_pdf(rep)
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        now = now_for(db, ev.space_id)
        m = materials.store_file(db, ev, "report_pdf", pdf, f"{ev.slug}-summary.pdf", "", {"stats": rep["stats"]}, now)
        db.add(Summary(event_id=ev.id, content={k: rep[k] for k in ("stats", "review_text", "next_actions", "suggestions")},
                       material_id=m.id, generated_at=now))
        return {"material": materials.serialize_material(m, ""), "stats": rep["stats"],
                "summary_source": {k: v for k, v in rep["summary_source"].items() if k != "llm"}, "ai_error": ai_error}


def _run_plan_pdf(job: Job) -> dict:
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        rev = db.scalar(select(Revision).where(Revision.event_id == ev.id).order_by(Revision.no.desc()).limit(1))
        if rev is None:
            raise AppError("尚未生成策划案", code="CONFLICT", status=409)
        plan = dict(rev.plan)
        tasks = {t.id.split(":", 1)[1]: t.done for t in db.scalars(select(Task).where(Task.event_id == ev.id)).all()}
        for p in plan["prep"]:
            p["done"] = tasks.get(p["id"], p["done"])
        info = {"title": ev.title, "when": fmt_range(ev.start_at, ev.end_at, ev.timezone), "location": ev.location,
                "fee": materials.fee_text(ev.fee_cents), "capacity": ev.capacity}
        label = f"第 {rev.no} 版 · {engine_label(rev)}"
    pdf = render.render_plan_pdf(info, plan, label)
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        m = materials.store_file(db, ev, "plan_pdf", pdf, f"{ev.slug}-plan-v{rev.no}.pdf", "", {"revision_no": rev.no}, now_for(db, ev.space_id))
        return {"material": materials.serialize_material(m, "")}


def _run_copy(job: Job) -> dict:
    """Model-written WeChat article + Moments post; every fact must appear verbatim (else repair, else error)."""
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        db.expunge(ev)
    view = materials.draft_view(ev)
    must = materials.copy_facts(ev, view)
    url = materials.register_url(ev.slug)
    msgs = llm.copy_messages(ev, must, url, job.params.get("instructions", ""))
    data, trace = llm.chat_json(msgs, validate=materials.llm_copy_validator(ev, view), purpose="copy", space_id=job.space_id)
    meta = trace.as_dict()
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        ev.copy_wechat, ev.copy_moments = data["wechat"], data["moments"]
        ev.copy_source, ev.copy_edited = "llm", False
        ev.copy_meta = {**meta, "fields_hash": materials.fields_hash(ev), "poster": data.get("poster")}
        # the poster's slogan/subtitle/art come from this call: re-render so poster and copy stay one version
        mj = create_job(db, ev.space_id, ev.id, "materials.generate", {"source": "published" if ev.published_snapshot else "draft"})
        return {"copy": data, "llm": meta, "materials_job": mj.id}


def generate_ai_summary(job: Job) -> dict:
    """Model-written review + suggestions from aggregate numbers only (never names or contacts).
    Every number in the text must be one of the computed statistics (else repair, else error).
    A failure is recorded against the numbers it was for, so the page shows why it fell back."""
    from .report import stats_hash, summary_facts, summary_validator
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        rep = build_report(db, ev)
    facts, h = summary_facts(rep), stats_hash(rep["stats"])
    try:
        data, trace = llm.chat_json(llm.summary_messages(facts, job.params.get("instructions", "")),
                                    validate=summary_validator(facts), purpose="summary", space_id=job.space_id)
    except Exception as e:
        with session_scope() as db:
            ev = db.get(Event, job.event_id)
            prev = ev.summary_ai if isinstance(ev.summary_ai, dict) else {}
            ev.summary_ai = {**prev, "failed": {"stats_hash": h, "message": getattr(e, "message", None) or str(e),
                                                "code": getattr(e, "code", "INTERNAL"), "at": iso(now_for(db, ev.space_id))}}
        raise
    meta = trace.as_dict()
    with session_scope() as db:
        ev = db.get(Event, job.event_id)
        ev.summary_ai = {**data, "stats_hash": h, "model": trace.model, "llm": meta}
    return {"summary": data, "llm": meta}


def _run_summary(job: Job) -> dict:
    return generate_ai_summary(job)


def queue_ai_copy(db: Session, space: Space, ev: Event, reason: str, engine: Optional[str] = None) -> Optional[Job]:
    """When the model is the engine (ENGINE_DEFAULT, or the caller's), publishing / regenerating also asks it for
    copy + poster lines (AUTO_AI_COPY). Hand-edited or model copy that still states the current facts is kept."""
    from ..config import get_settings, resolve_engine
    s = get_settings()
    if not s.auto_ai_copy or (engine or resolve_engine(s.engine_default)) != "llm":
        return None
    if (ev.copy_edited or ev.copy_source == "llm") and materials.copy_current(ev, materials.draft_view(ev)):
        return None  # hand-edited or model copy that still states the current facts is kept
    pending = db.scalar(select(Job).where(Job.event_id == ev.id, Job.kind == "copy.generate",
                                          Job.status.in_(("queued", "running"))).limit(1))
    if pending is not None:
        return pending
    count_llm_call(db, space)
    return create_job(db, space.id, ev.id, "copy.generate", {"engine": "llm", "auto": reason})


RUNNERS = {"plan.generate": _run_plan, "materials.generate": _run_materials, "report.pdf": _run_report_pdf, "plan.pdf": _run_plan_pdf,
           "copy.generate": _run_copy, "summary.generate": _run_summary}


def execute(job_id: str) -> None:
    """Run a claimed job to completion and persist its outcome."""
    with session_scope() as db:
        job = db.get(Job, job_id)
        db.expunge(job)
    try:
        result = RUNNERS[job.kind](job)
        status, error = "succeeded", None
    except AppError as e:
        result, status, error = None, "failed", {"code": e.code, "message": e.message}
        if isinstance(e.details, dict):
            error["details"] = {k: e.details[k] for k in ("errors", "llm", "request_id", "upstream_request_id", "http_status") if k in e.details}
    except render.RenderError as e:
        result, status, error = None, "failed", {"code": "RENDER_CHECK_FAILED", "message": str(e)}
    except Exception as e:  # noqa: BLE001 — recorded, not swallowed
        traceback.print_exc()
        result, status, error = None, "failed", {"code": "INTERNAL", "message": f"{type(e).__name__}: {str(e)[:200]}"}
    with session_scope() as db:
        j = db.get(Job, job_id)
        j.status, j.result, j.error, j.progress, j.finished_at = status, result, error, 100, utcnow()
        j.locked_by = None


def is_model_job(kind: str, params: Optional[dict]) -> bool:
    """Jobs that wait on the model gateway (up to minutes). The worker runs them on their own threads so
    notifications, posters and PDFs never queue behind a model call."""
    params = params or {}
    if kind == "plan.generate":
        return params.get("engine") == "llm"
    if kind == "report.pdf":
        return bool(params.get("ai"))
    return kind in ("copy.generate", "summary.generate")


def claim_next(worker_id: str, lane: Optional[str] = None) -> Optional[str]:
    """lane: None = any job (inline/test runs), "fast" = no model calls, "model" = model calls only."""
    now = utcnow()
    with session_scope() as db:
        # crash recovery: running jobs whose lease expired go back to the queue (max 3 attempts)
        for j in db.scalars(select(Job).where(Job.status == "running", Job.locked_until < now)).all():
            if j.attempts >= 3:
                j.status, j.error, j.finished_at = "failed", {"code": "INTERRUPTED", "message": "任务多次中断"}, now
            else:
                j.status = "queued"
        j = None
        for cand in db.scalars(select(Job).where(Job.status == "queued").order_by(Job.created_at).limit(200)):
            if lane is None or (lane == "model") == is_model_job(cand.kind, cand.params):
                j = cand
                break
        if j is None:
            return None
        # model calls (up to 1 + SAIG_MAX_REPAIRS calls × SAIG_TIMEOUT each, plus retries) need a longer lease
        slow = is_model_job(j.kind, j.params) or j.kind in ("plan.generate", "copy.generate", "summary.generate")
        lease = timedelta(minutes=15) if slow else timedelta(minutes=3)
        res = db.execute(update(Job).where(Job.id == j.id, Job.status == "queued").values(
            status="running", locked_by=worker_id, locked_until=now + lease, attempts=Job.attempts + 1, progress=10))
        return j.id if res.rowcount == 1 else None


def run_inline(db: Session, job: Job) -> Job:
    """Execute immediately (used by demo loading); caller must have committed the job row."""
    db.commit()
    with session_scope() as s:
        s.execute(update(Job).where(Job.id == job.id).values(status="running", attempts=Job.attempts + 1, locked_by="inline",
                                                             locked_until=utcnow() + timedelta(minutes=3)))
    execute(job.id)
    db.expire_all()
    return db.get(Job, job.id)


def count_llm_call(db: Session, space: Space) -> None:
    """Statistics only: model calls are not capped per space (no demo quota)."""
    space.llm_calls += 1
