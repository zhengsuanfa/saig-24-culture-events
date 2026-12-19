"""Promotional copy + poster/QR files. Files are written to DATA_DIR/files/<event>/
with SHA-256 recorded; downloads stream the real bytes back."""
from __future__ import annotations

import hashlib
import re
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
RULES_CTA = "扫码进入报名页 · 每人限报 1 位"  # rules-template banner line (labelled 规则模板 when used)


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
    hook = f"这个{st:%m月%d日}，一起走进{main}。"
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


def llm_copy_validator(ev: Event, view: dict):
    """Model copy must state every fact verbatim, carry the register link and the purpose notice, and
    must not contradict fee/date or include contact data. Errors are sent back for repair."""
    from . import llm, planner
    url = register_url(ev.slug)
    st = local(view["start_at"], ev.timezone)

    def validate(raw):
        if not isinstance(raw, dict) or not all(isinstance(raw.get(k), str) and raw.get(k).strip() for k in ("wechat", "moments")):
            return None, ["必须输出 {\"wechat\": string, \"moments\": string}"]
        out = {"wechat": raw["wechat"].strip(), "moments": raw["moments"].strip()}
        errs = []
        names = {"date": "日期", "time": "开始时间", "location": "地点", "capacity": "名额", "fee": "费用"}
        facts = copy_facts(ev, view)
        for ch, label in (("wechat", "公众号"), ("moments", "朋友圈")):
            text = out[ch]
            miss = copy_missing(ev, view, text, ch)
            errs += [f"{label}文案缺少{names[k]}「{facts[k]}」（须原样出现）" for k in miss]
            if url not in text:
                errs.append(f"{label}文案缺少报名链接 {url}")
            if llm.EMAIL_RE.search(text) or llm.MOBILE_RE.search(text):
                errs.append(f"{label}文案出现了手机号或邮箱")
            if view["fee_cents"] == 0 and ("收费" in text or planner.FEE_RE.search(text)):
                errs.append(f"{label}文案写了收费，活动免费")
            if view["fee_cents"] > 0 and "免费" in text:
                errs.append(f"{label}文案写了免费，活动收费 {fee_text(view['fee_cents'])}")
            for m, d in planner.DATE_MD_RE.findall(text):
                if (int(m), int(d)) != (st.month, st.day):
                    errs.append(f"{label}文案出现了不一致的日期 {m}月{d}日")
        poster = raw.get("poster")
        if not isinstance(poster, dict):
            errs.append("缺少 poster{slogan, subtitle, art}")
        else:
            slogan = str(poster.get("slogan") or "").strip()
            subtitle = str(poster.get("subtitle") or "").strip()
            art = str(poster.get("art") or "").strip()
            if not 4 <= len(slogan) <= 18:
                errs.append(f"poster.slogan 长度 {len(slogan)} 字，应为 6–16 字")
            for name, val in (("slogan", slogan), ("subtitle", subtitle)):
                if re.search(r"\d|https?://|www\.|免费|元|¥", val) or llm.EMAIL_RE.search(val) or llm.MOBILE_RE.search(val):
                    errs.append(f"poster.{name} 不能含数字、价格、链接或联系方式（这些由系统按活动数据排版）")
            if len(subtitle) > 18:
                errs.append(f"poster.subtitle 长度 {len(subtitle)} 字，应不超过 16 字")
            if art not in render.POSTER_ART:
                errs.append(f"poster.art 必须是 {', '.join(render.POSTER_ART)} 之一")
            elif not art_allowed(art, ev, view):
                errs.append(f"poster.art「{art}」画面含「{render.POSTER_ART[art]['place']}」地名，与活动地点不符，请改选通用插画")
            out["poster"] = {"slogan": slogan, "subtitle": subtitle if not view.get("subtitle") else "", "art": art}
        if not 150 <= len(out["wechat"]) <= 1500:
            errs.append(f"公众号文案长度 {len(out['wechat'])} 字，应在 150–1500 字")
        if not 30 <= len(out["moments"]) <= 240:
            errs.append(f"朋友圈文案长度 {len(out['moments'])} 字，应在 30–240 字")
        if "仅用于本次活动" not in out["wechat"]:
            errs.append("公众号文案缺少用途告知「报名信息仅用于本次活动签到与通知」")
        return out, errs
    return validate


def copy_label(ev: Event) -> str:
    if ev.copy_edited:
        return "人工编辑"
    if ev.copy_source == "llm":
        return f"模型生成 · {(ev.copy_meta or {}).get('model') or '大模型'}"
    return "规则模板（离线，非大模型）"


def copy_current(ev: Event, view: dict) -> bool:
    """The stored copy still states the event's current date/time/place/fee/capacity."""
    return bool(ev.copy_wechat) and not copy_missing(ev, view, ev.copy_wechat, "wechat") \
        and not copy_missing(ev, view, ev.copy_moments, "moments")


def art_allowed(key: str, ev: Event, view: dict) -> bool:
    a = render.POSTER_ART.get(key)
    if a is None:
        return False
    return not a["place"] or a["place"] in f"{view['title']}{view['location']}{view.get('meet_point') or ''}"


def rules_art(ev: Event, view: dict) -> str:
    """Fallback art choice from the assets' own metadata (a place-bound asset only for an event held there)."""
    for key, a in render.POSTER_ART.items():
        if a["place"] and art_allowed(key, ev, view):
            return key
    return next(k for k, a in render.POSTER_ART.items() if not a["place"])


def poster_copy(ev: Event, view: dict) -> dict:
    """Slogan (banner line), optional subtitle and art for the poster: the model's validated choice when the
    current copy came from the model, else the labelled rules template. Title, date, place, fee and QR are
    never taken from the model — they are typeset from the event data."""
    # model lines only while the model copy they came with is still current (one version for copy + poster)
    p = (ev.copy_meta or {}).get("poster") if ev.copy_source == "llm" and copy_current(ev, draft_view(ev)) else None
    if isinstance(p, dict) and p.get("slogan") and art_allowed(p.get("art", ""), ev, view):
        return {"cta": p["slogan"], "subtitle": p.get("subtitle") or "", "art": p["art"], "source": "llm",
                "label": f"模型生成 · {(ev.copy_meta or {}).get('model') or '大模型'}"}
    return {"cta": RULES_CTA, "subtitle": "", "art": rules_art(ev, view), "source": "rules", "label": "规则模板（离线，非大模型）"}


def poster_info(ev: Event, view: dict) -> dict:
    main, sub = split_title(view["title"], view["subtitle"])
    fee = fee_text(view["fee_cents"])
    checkin = f" · {view['checkin_time']} 签到" if view["checkin_time"] else ""
    pc = poster_copy(ev, view)
    return {
        "title_main": main, "title_sub": sub or pc["subtitle"],
        "date_line": fmt_range(view["start_at"], view["end_at"], ev.timezone),
        "location": view["location"], "fee_line": f"{fee} · 限{view['capacity']}人{checkin}",
        "register_url": register_url(ev.slug), "art": pc["art"], "cta": pc["cta"],
        "copy_source": pc["source"], "copy_label": pc["label"],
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
    meta = {"texts": out["texts"], "register_url": out["info"]["register_url"],
            "poster_copy": {"source": out["info"]["copy_source"], "label": out["info"]["copy_label"], "art": out["info"]["art"]}}
    png = store_file(db, ev, "poster_png", out["png"], f"{base}-poster.png", out["fields_hash"], meta, now)
    pdf = store_file(db, ev, "poster_pdf", out["pdf"], f"{base}-poster.pdf", out["fields_hash"], meta, now)
    qr = store_file(db, ev, "qr_png", out["qr"], f"{base}-qr.png", out["fields_hash"], {"register_url": out["info"]["register_url"]}, now)
    keep = (ev.copy_edited or ev.copy_source == "llm") and copy_current(ev, draft_view(ev))
    if not keep:  # edited/model copy that no longer matches time/place/fee/capacity is regenerated (labelled rules)
        ev.copy_wechat = out["copy"]["wechat"]
        ev.copy_moments = out["copy"]["moments"]
        ev.copy_source = "rules"
        ev.copy_edited = False
        ev.copy_meta = None
    return {"poster_png": png.id, "poster_pdf": pdf.id, "qr_png": qr.id}
