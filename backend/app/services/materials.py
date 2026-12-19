"""Promotional copy + poster/QR files. Files are written to DATA_DIR/files/<event>/
with SHA-256 recorded; downloads stream the real bytes back."""
from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import fmt_range, iso, local
from ..db import utcnow
from ..config import get_settings
from ..models import Event, Material
from . import render
from .events import fields_hash, public_view_fields, register_url, snapshot, split_title

MIME = {"poster_png": "image/png", "qr_png": "image/png", "poster_pdf": "application/pdf",
        "report_pdf": "application/pdf", "plan_pdf": "application/pdf"}
ILLUSTRATION_RE = ("黎黄陂", "声音", "录音", "街巷", "采声")


def fee_text(cents: int) -> str:
    return "免费" if cents == 0 else f"¥{cents / 100:g}/人"


def draft_view(ev: Event) -> dict:
    return {"title": ev.title, "subtitle": ev.subtitle, "start_at": ev.start_at, "end_at": ev.end_at,
            "checkin_time": ev.checkin_time, "location": ev.location, "meet_point": ev.meet_point,
            "fee_cents": ev.fee_cents, "capacity": ev.capacity}


def generate_copy(ev: Event, view: dict) -> dict:
    main, sub = split_title(view["title"], view["subtitle"])
    when = fmt_range(view["start_at"], view["end_at"], ev.timezone)
    st = local(view["start_at"], ev.timezone)
    place = view["location"]
    fee = fee_text(view["fee_cents"])
    checkin = f"{view['checkin_time']} 签到 · " if view["checkin_time"] else ""
    url = register_url(ev.slug)
    theme = (ev.theme or "").strip()
    hook = "闭上眼，你还认得这条街吗？" if any(k in f"{main}{theme}" for k in ("听见", "声音", "录音")) else f"这个{st:%m月%d日}，一起走进{main}。"
    lead_line = theme if theme else f"一场在{place}发生的小型文化活动。"
    wechat = (f"{main}\n{sub}\n\n{hook}\n{lead_line}\n\n"
              f"时间：{when}\n地点：{place}\n{checkin}{fee} · 限{view['capacity']}人\n\n"
              f"点击文末「活动报名」预约，或打开报名页：{url}\n"
              f"报名信息仅用于本次活动签到与通知，活动结束后按期删除。")
    moments = (f"{hook}{st:%m.%d}（{'一二三四五六日'[st.weekday()]}）{st:%H:%M}，{place}，{main}·{sub}。"
               f"{fee}，限{view['capacity']}人，先到先得 → {url}")
    return {"wechat": wechat, "moments": moments}


def copy_facts(ev: Event, view: dict) -> dict:
    """Facts every piece of copy must state verbatim (consistency with poster/registration page)."""
    st, en = local(view["start_at"], ev.timezone), local(view["end_at"], ev.timezone)
    return {"date": f"{st:%Y.%m.%d}", "time": f"{st:%H:%M}", "location": view["location"],
            "capacity": f"{view['capacity']}人", "fee": fee_text(view["fee_cents"])}


def copy_missing(ev: Event, view: dict, text: str, channel: str) -> list:
    facts = copy_facts(ev, view)
    if channel == "moments":
        st = local(view["start_at"], ev.timezone)
        facts["date"] = f"{st:%m.%d}" if f"{st:%Y.%m.%d}" not in text else f"{st:%Y.%m.%d}"
    return [k for k, v in facts.items() if v not in text]


def poster_info(ev: Event, view: dict) -> dict:
    main, sub = split_title(view["title"], view["subtitle"])
    fee = fee_text(view["fee_cents"])
    checkin = f" · {view['checkin_time']} 签到" if view["checkin_time"] else ""
    return {
        "title_main": main, "title_sub": sub,
        "date_line": fmt_range(view["start_at"], view["end_at"], ev.timezone),
        "location": view["location"], "fee_line": f"{fee} · 限{view['capacity']}人{checkin}",
        "register_url": register_url(ev.slug),
        "illustration": any(k in f"{view['title']}{ev.theme}" for k in ILLUSTRATION_RE),
    }


def store_file(db: Session, ev: Event, kind: str, data: bytes, filename: str, fhash: str, meta: Optional[dict] = None,
               now: Optional[datetime] = None) -> Material:
    d = get_settings().files_dir / ev.id
    d.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    path = d / f"{kind}-{digest[:12]}{Path(filename).suffix}"
    path.write_bytes(data)
    m = Material(event_id=ev.id, kind=kind, filename=filename, mime=MIME[kind], path=str(path), size=len(data), sha256=digest,
                 fields_hash=fhash, schedule_version=ev.schedule_version, meta=meta or {})
    m.created_at = utcnow()  # wall clock: file creation order must not depend on a frozen demo clock
    db.add(m)
    db.flush()
    return m


def latest(db: Session, event_id: str, kind: str) -> Optional[Material]:
    return db.scalar(select(Material).where(Material.event_id == event_id, Material.kind == kind).order_by(Material.created_at.desc(), Material.id.desc()).limit(1))


def serialize_material(m: Material, current_hash: str) -> dict:
    return {"id": m.id, "kind": m.kind, "filename": m.filename, "mime": m.mime, "size": m.size, "sha256": m.sha256,
            "schedule_version": m.schedule_version,
            "stale": bool(current_hash) and m.kind in ("poster_png", "poster_pdf", "qr_png") and m.fields_hash != current_hash,
            "created_at": iso(m.created_at), "download_url": f"/events/{m.event_id}/materials/{m.id}/download", "meta": m.meta}


def render_materials(ev: Event, source: str = "draft") -> dict:
    """Pure rendering step (no DB writes) so it can run outside a transaction."""
    view = draft_view(ev) if source == "draft" else public_view_fields(ev)
    info = poster_info(ev, view)
    png, pdf, texts = render.render_poster(info)
    snap = snapshot(ev) if source == "draft" else ev.published_snapshot
    return {"png": png, "pdf": pdf, "qr": render.qr_png(info["register_url"]), "texts": texts, "info": info,
            "copy": generate_copy(ev, view), "fields_hash": fields_hash(ev, snap)}


def save_rendered(db: Session, ev: Event, out: dict, now: datetime) -> dict:
    base = f"{ev.slug}-v{ev.schedule_version}"
    meta = {"texts": out["texts"], "register_url": out["info"]["register_url"]}
    png = store_file(db, ev, "poster_png", out["png"], f"{base}-poster.png", out["fields_hash"], meta, now)
    pdf = store_file(db, ev, "poster_pdf", out["pdf"], f"{base}-poster.pdf", out["fields_hash"], meta, now)
    qr = store_file(db, ev, "qr_png", out["qr"], f"{base}-qr.png", out["fields_hash"], {"register_url": out["info"]["register_url"]}, now)
    view = draft_view(ev)
    keep = ev.copy_edited and ev.copy_wechat and not copy_missing(ev, view, ev.copy_wechat, "wechat") \
        and not copy_missing(ev, view, ev.copy_moments, "moments")
    if not keep:  # edited copy that no longer matches time/place/fee/capacity is regenerated
        ev.copy_wechat = out["copy"]["wechat"]
        ev.copy_moments = out["copy"]["moments"]
        ev.copy_source = "rules"
        ev.copy_edited = False
    return {"poster_png": png.id, "poster_pdf": pdf.id, "qr_png": qr.id}
