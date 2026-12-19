"""Judge demo sessions: isolated spaces, demo clock, local mailbox view, QR scan,
fault injection, fixture check-ins. A demo token can only act on its own space."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import providers
from ..clock import iso, space_now
from ..config import get_settings
from ..db import get_db
from ..deps import Principal, issue_token, principal
from ..errors import AppError, Forbidden, NotFound, ValidationFailed
from ..models import Archive, Checkin, DemoMaterial, MessageOutbox, Registration, User
from ..ratelimit import check
from ..schemas import ClockIn, FaultIn, ResetIn
from ..security import mask_contact, mask_text
from ..services import demo as demosvc
from ..services import materials
from ..services.events import register_url, serialize_event

router = APIRouter(prefix="/demo", tags=["demo"])


def own_demo(p: Principal, demo_id: str):
    if p.space.kind != "demo" or p.space.id != demo_id:
        raise Forbidden("只能操作自己的演示空间")
    return p.space


def session_payload(db: Session, sp, token: str = "") -> dict:
    ev = demosvc.demo_event(db, sp)
    return {"demo_id": sp.id, "token": token, "space_id": sp.id, "event_id": ev.id if ev else None, "slug": ev.slug if ev else None,
            "register_url": register_url(ev.slug) if ev else None,
            "clock": {"now": iso(space_now(sp)), "mode": sp.clock_mode, "timezone": "Asia/Shanghai"},
            "created_at": iso(sp.created_at), "expires_at": iso(sp.expires_at)}


@router.post("/sessions", status_code=201, summary="Create an isolated demo space with the fictional event loaded")
def create(request: Request, db: Session = Depends(get_db)):
    check("demo:create", get_settings().demo_rate_per_hour, 3600)
    check(f"demo:create:{request.client.host if request.client else '-'}", get_settings().demo_rate_per_ip_hour, 3600)
    sp = demosvc.new_space(db)
    user = db.scalar(select(User).where(User.space_id == sp.id))
    tok = issue_token(db, user, hours=24)
    db.commit()
    demosvc.load_demo(db, sp)
    db.commit()
    return session_payload(db, sp, tok)


@router.get("/sessions/{demo_id}")
def get_state(demo_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    sp = own_demo(p, demo_id)
    out = session_payload(db, sp)
    ev = demosvc.demo_event(db, sp)
    st = demosvc.state(db, sp)
    try:
        st["counts"]["mailbox"] = len(providers.sink_messages(sp.id))
    except Exception:  # noqa: BLE001
        st["counts"]["mailbox"] = -1
    out.update(event=serialize_event(db, ev) if ev else None, counts=st["counts"])
    return out


@router.post("/sessions/{demo_id}/reset", summary="Wipe ONLY this demo space and reload the fixtures (confirm required)")
def reset(demo_id: str, body: ResetIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    sp = own_demo(p, demo_id)
    if not body.confirm:
        raise ValidationFailed("需要 confirm=true 才会清空本次演示", details={"confirm": "required"})
    demosvc.wipe(db, sp)
    db.commit()
    demosvc.load_demo(db, sp)
    db.commit()
    return session_payload(db, sp)


@router.post("/sessions/{demo_id}/clock", summary="Advance the demo clock (never the system clock)")
def clock(demo_id: str, body: ClockIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    sp = own_demo(p, demo_id)
    ev = demosvc.demo_event(db, sp)
    if body.preset:
        if ev is None:
            raise NotFound("演示活动不存在")
        to = demosvc.clock_preset(ev, body.preset)
    elif body.to:
        to = body.to
    else:
        raise ValidationFailed("需要 preset 或 to", details={"preset": "required"})
    demosvc.advance(db, sp, to)
    db.commit()
    return {"now": iso(space_now(sp)), "mode": sp.clock_mode, "timezone": "Asia/Shanghai"}


@router.get("/sessions/{demo_id}/mailbox", summary="Messages the local sink received for this demo space (masked)")
def mailbox(demo_id: str, p: Principal = Depends(principal)):
    sp = own_demo(p, demo_id)
    try:
        items = providers.sink_messages(sp.id)
    except Exception as e:  # noqa: BLE001
        raise AppError(f"本地收件器不可达：{type(e).__name__}", code="UPSTREAM_FAILED", status=502)
    out = []
    for m in items:
        kind = "email" if "@" in m["rcpt"] else "phone"
        out.append({"id": m["id"], "message_id": m["message_id"], "channel": m["channel"], "to_masked": mask_contact(kind, m["rcpt"].lower()),
                    "subject": m["subject"], "body": mask_text(m["body"]), "received_at": m["received_at"],
                    "provider": "local-smtp-sink" if m["channel"] == "email" else "sms-sandbox", "duplicates": m["duplicates"],
                    "note": "本地收件器，非外部提供商回执"})
    return {"items": out, "note": "本地收件器（项目内 SMTP 服务 / 短信沙箱），不会转发到真实邮箱或手机"}


@router.post("/sessions/{demo_id}/scan", summary="Decode the QR code inside the current poster PNG and compare with the registration URL")
def scan(demo_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    import cv2
    import numpy as np
    sp = own_demo(p, demo_id)
    ev = demosvc.demo_event(db, sp)
    m = materials.latest(db, ev.id, "poster_png") if ev else None
    if m is None:
        raise NotFound("海报尚未生成")
    data = open(m.path, "rb").read()
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    expected = register_url(ev.slug)
    return {"decoded": decoded or None, "matches_register_url": decoded == expected, "expected_url": expected, "poster_sha256": m.sha256,
            "poster_material_id": m.id, "decoder": "OpenCV QRCodeDetector（服务端解码海报 PNG 实际像素）"}


@router.post("/sessions/{demo_id}/fault", summary="Make the local sink temporarily reject one pending reminder recipient")
def fault(demo_id: str, body: FaultIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    sp = own_demo(p, demo_id)
    ev = demosvc.demo_event(db, sp)
    row = db.scalar(select(MessageOutbox).where(MessageOutbox.event_id == ev.id, MessageOutbox.status.in_(("queued", "retry")))
                    .order_by(MessageOutbox.kind.desc(), MessageOutbox.created_at).limit(1))
    if row is None:
        raise AppError("没有待发送的通知可用于演示失败重试（先重置演示或新报名一人）", code="CONFLICT", status=409)
    reg = db.get(Registration, row.registration_id)
    providers.sink_fault(reg.contact_norm, body.failures, message_id=row.message_id)
    return {"recipient_masked": reg.contact_masked, "failures": body.failures, "outbox_id": row.id, "kind": row.kind,
            "note": f"本地收件器将对这一条通知临时拒收 {body.failures} 次（451），worker 按退避重试后成功"}


@router.post("/sessions/{demo_id}/fixture-checkins", summary="Check in rows marked signed_in=true and archive the fixture's sound segments")
def fixture_checkins(demo_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    sp = own_demo(p, demo_id)
    ev = demosvc.demo_event(db, sp)
    rows = demosvc.csv_rows(demosvc.read_fixture("registrations.csv", sp.id, db))
    now = space_now(sp)
    checked = 0
    for r in rows:
        if str(r.get("signed_in", "")).lower() != "true":
            continue
        reg = db.scalar(select(Registration).where(Registration.event_id == ev.id, Registration.contact_norm == r["contact"].strip().lower(),
                                                   Registration.status == "active"))
        if reg and not db.scalar(select(Checkin.id).where(Checkin.registration_id == reg.id)):
            db.add(Checkin(event_id=ev.id, registration_id=reg.id, method="fixture", checked_in_at=now))
            checked += 1
    sounds = json.loads(demosvc.read_fixture("event.json", sp.id, db)).get("sounds", {})
    import hashlib

    from ..config import get_settings as gs
    added = 0
    for ci, (cat, n) in enumerate(sounds.items()):
        have = len(db.scalars(select(Archive.id).where(Archive.event_id == ev.id, Archive.category == cat)).all())
        for i in range(have, int(n)):
            data = demosvc.wav_bytes(220 + ci * 110 + i * 7)
            digest = hashlib.sha256(data).hexdigest()
            d = gs().files_dir / ev.id / "archives"
            d.mkdir(parents=True, exist_ok=True)
            path = d / f"{digest[:16]}.bin"
            path.write_bytes(data)
            db.add(Archive(event_id=ev.id, category=cat, filename=f"{cat}-{i + 1:02d}.wav", path=str(path), mime="audio/wav", size=len(data),
                           sha256=digest, duration_ms=400, created_at=now))
            added += 1
    db.commit()
    return {"checked_in": checked, "archives": added}


@router.post("/sessions/{demo_id}/materials", summary="Import judge material (registrations.csv / challenge.csv / event.json) into this demo space only")
async def import_material(demo_id: str, file: UploadFile = File(...), p: Principal = Depends(principal), db: Session = Depends(get_db)):
    sp = own_demo(p, demo_id)
    raw = await file.read(256 * 1024 + 1)
    if len(raw) > 256 * 1024:
        raise AppError("材料文件不超过 256 KB", code="TOO_LARGE", status=413)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppError("仅接受 UTF-8 文本（CSV/JSON）", code="UNSUPPORTED_MEDIA", status=415)
    name = (file.filename or "").lower()
    if name.endswith(".json"):
        try:
            data = json.loads(text)
            for k in ("title", "start", "end", "capacity"):
                assert k in data
        except (ValueError, AssertionError):
            raise ValidationFailed("event.json 需要 title/start/end/capacity 字段", details={"file": "invalid_event_json"})
        kind, rows = "event", 1
    else:
        rows_l = demosvc.csv_rows(text)
        if not rows_l or not {"alias", "contact", "consent"} <= set(rows_l[0].keys()):
            raise ValidationFailed("CSV 需要表头 alias,contact,consent", details={"file": "invalid_csv"})
        kind = "challenge" if "expected" in rows_l[0] else "registrations"
        rows = len(rows_l)
    db.add(DemoMaterial(space_id=sp.id, kind=kind, filename=file.filename or kind, content=text))
    db.commit()
    return {"kind": kind, "rows": rows, "accepted": True,
            "message": f"已存入本演示空间（{kind}，{rows} 行），仅用于本次演示与用例重测；重置演示后按新材料载入"}
