"""Isolated judge demo spaces. Each demo gets its own Space (frozen clock, own
organiser token, own event, own mailbox partition). Fixtures are loaded through
the same service functions the real API uses; nothing is written to the
organisation space. Reset only ever touches the caller's demo space."""
from __future__ import annotations

import csv
import io
import json
import math
import secrets
import struct
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import iso, reminder_due, set_clock, space_now
from ..config import FIXTURES
from ..db import utcnow
from ..models import DemoMaterial, Event, Material, Registration, Space, User
from . import jobs as jobsvc
from . import materials, notify, planner
from . import registration as regsvc
from .events import create_event, public_view_fields, snapshot

DEMO_START_CLOCK = datetime.fromisoformat("2026-12-20T10:00:00+08:00")
DEMO_OWNERS = ["林青", "陈禾"]  # demo input (fixture has no owners); editable in the product
DEMO_BUDGET_CENTS = 60000  # demo input: ¥600 budget ceiling
DEMO_THEME = "沿黎黄陂路采集脚步、门铃、风声等街巷声音，回到起点拼成一张可以听的声音地图"


def read_fixture(name: str, space_id: Optional[str] = None, db: Optional[Session] = None) -> str:
    if db is not None and space_id:
        kind = {"registrations.csv": "registrations", "challenge.csv": "challenge", "event.json": "event"}[name]
        m = db.scalar(select(DemoMaterial).where(DemoMaterial.space_id == space_id, DemoMaterial.kind == kind)
                      .order_by(DemoMaterial.created_at.desc()).limit(1))
        if m:
            return m.content
    return (FIXTURES / name).read_text(encoding="utf-8-sig")


def csv_rows(text: str) -> List[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def event_fields(ev_json: dict) -> dict:
    title = ev_json["title"]
    return {
        "title": title, "subtitle": "", "theme": ev_json.get("theme", DEMO_THEME),
        "start_at": datetime.fromisoformat(ev_json["start"]), "end_at": datetime.fromisoformat(ev_json["end"]),
        "timezone": ev_json.get("timezone", "Asia/Shanghai"), "checkin_time": ev_json.get("checkin", ""),
        "location": ev_json.get("location", ev_json.get("meet", "")), "meet_point": ev_json.get("meet", ""),
        "fee_cents": int(round(float(ev_json.get("fee", 0)) * 100)), "capacity": int(ev_json["capacity"]),
        "budget_cents": int(ev_json.get("budget_cents", DEMO_BUDGET_CENTS)), "equipment": ev_json.get("equipment", {}),
        "owners": ev_json.get("owners", DEMO_OWNERS), "registration_deadline": None, "retention_days": int(ev_json.get("retention_days", 30)),
        # check-in archive kinds come from the material (its "sounds" block), not from the app
        "archive_categories": list(ev_json.get("archive_categories") or (ev_json.get("sounds") or {}).keys())[:8],
    }


def new_space(db: Session) -> Space:
    sid = f"demo_{secrets.token_hex(5)}"
    sp = Space(id=sid, kind="demo", name=f"评委演示 {sid[-6:]}", clock_mode="frozen", clock_value=DEMO_START_CLOCK,
               created_at=utcnow(), expires_at=utcnow() + timedelta(hours=24))
    db.add(sp)
    db.add(User(space_id=sid, username=f"judge-{sid}", name="评委演示", role="demo"))
    db.flush()
    return sp


def build_event(db: Session, sp: Space, ev_json: dict, publish: bool = True, slug_hint: str = "lihuangpi",
                engine: Optional[str] = None) -> Event:
    """engine: None = DEMO_ENGINE setting (auto → the model when SAIG is configured). With the model, the plan is
    written by a worker job (fallback_rules: a model failure saves a rules plan labelled 「模型失败后降级」)."""
    from ..config import get_settings, resolve_engine
    ev = create_event(db, sp, event_fields(ev_json), slug_hint=slug_hint)
    engine = engine or resolve_engine(get_settings().demo_engine)
    if engine == "llm":
        jobsvc.count_llm_call(db, sp)
        jobsvc.create_job(db, sp.id, ev.id, "plan.generate", {"engine": "llm", "fallback_rules": True, "instructions": ""})
    else:
        plan, validation = planner.validate_plan(planner.rules_plan(ev), ev)
        why = "大模型未配置" if not get_settings().llm_configured else f"DEMO_ENGINE={get_settings().demo_engine}"
        jobsvc.save_revision(db, ev, plan, validation, "rules", None, f"演示载入：规则引擎生成（{why}）")
    if publish:
        ev.published_snapshot = snapshot(ev)
        ev.published_version = 1
        ev.status = "published"
    db.flush()
    return ev


def render_now(db: Session, ev: Event) -> None:
    out = materials.render_materials(ev, "published" if ev.published_snapshot else "draft")
    materials.save_rendered(db, ev, out, space_now(db.get(Space, ev.space_id)))


def import_registrations(db: Session, ev: Event, rows: List[dict], key_prefix: str) -> List[dict]:
    results = []
    for i, r in enumerate(rows):
        body = {"alias": r.get("alias", ""), "contact": r.get("contact", ""), "consent": str(r.get("consent", "")).lower() == "true", "remind": True}
        try:
            code, payload = regsvc.register(db, ev.slug, body, f"{key_prefix}-{i:03d}")
            db.commit()
            results.append({"row": i + 1, "alias": body["alias"], "status": code, "code": "CREATED", "remaining": payload["remaining"]})
        except Exception as e:  # noqa: BLE001
            db.rollback()
            results.append({"row": i + 1, "alias": body["alias"], "status": getattr(e, "status", 500), "code": getattr(e, "code", type(e).__name__)})
    return results


def load_demo(db: Session, sp: Space, engine: Optional[str] = None) -> Event:
    from ..config import get_settings, resolve_engine
    ev_json = json.loads(read_fixture("event.json", sp.id, db))
    engine = engine or resolve_engine(get_settings().demo_engine)
    ev = build_event(db, sp, ev_json, engine=engine)
    db.commit()
    render_now(db, ev)
    jobsvc.queue_ai_copy(db, sp, ev, "demo", engine=engine)  # model copy + poster lines (re-renders the poster when done)
    db.commit()
    import_registrations(db, ev, csv_rows(read_fixture("registrations.csv", sp.id, db)), f"demo-{sp.id}-base")
    db.refresh(ev)
    return ev


def demo_event(db: Session, sp: Space) -> Optional[Event]:
    return db.scalar(select(Event).where(Event.space_id == sp.id).order_by(Event.created_at).limit(1))


def wipe(db: Session, sp: Space) -> None:
    import shutil

    from ..config import get_settings
    from ..providers import sink_clear
    for ev in db.scalars(select(Event).where(Event.space_id == sp.id)).all():
        shutil.rmtree(get_settings().files_dir / ev.id, ignore_errors=True)
        db.delete(ev)
    sink_clear(sp.id)
    sp.clock_mode, sp.clock_value, sp.llm_calls = "frozen", DEMO_START_CLOCK, 0
    db.flush()


def clock_preset(ev: Event, preset: str) -> datetime:
    pv = public_view_fields(ev)
    if preset == "reminder":
        return reminder_due(pv["start_at"], ev.timezone)
    if preset == "start":
        return pv["start_at"]
    if preset == "event_end":
        return pv["end_at"] + timedelta(minutes=1)
    if preset == "retention":
        return pv["end_at"] + timedelta(days=ev.retention_days, minutes=1)
    raise ValueError(preset)


def advance(db: Session, sp: Space, to: datetime) -> None:
    if to < space_now(sp):
        from ..errors import ValidationFailed
        raise ValidationFailed("演示时钟只能向前推进", details={"to": iso(to), "now": iso(space_now(sp))})
    set_clock(sp, to)


def wav_bytes(freq: float, ms: int = 400, rate: int = 8000) -> bytes:
    n = int(rate * ms / 1000)
    frames = b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * freq * i / rate))) for i in range(n))
    hdr = b"RIFF" + struct.pack("<I", 36 + len(frames)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    return hdr + b"data" + struct.pack("<I", len(frames)) + frames


def state(db: Session, sp: Space) -> dict:
    from sqlalchemy import func

    from ..models import Checkin, MessageOutbox
    ev = demo_event(db, sp)
    c = lambda m, *w: db.scalar(select(func.count()).select_from(m).where(*w)) or 0  # noqa: E731
    return {"event_id": ev.id if ev else None, "slug": ev.slug if ev else None,
            "counts": {"registrations": c(Registration, Registration.event_id == (ev.id if ev else ""), Registration.status == "active"),
                       "checkins": c(Checkin, Checkin.event_id == (ev.id if ev else "")),
                       "outbox": c(MessageOutbox, MessageOutbox.space_id == sp.id)}}
