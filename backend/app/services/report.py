"""Post-event one-page summary. Every number is computed from registrations,
check-ins, outbox receipts and archive rows — nothing is hard-coded. The review text and
suggestions are written by the model from those aggregate numbers when SAIG is available
(validated: every number it states must be one of the computed ones); otherwise a rules
template is used and labelled as such."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..clock import fmt_range, iso, local, now_for, reminder_due
from ..models import Archive, Checkin, Event, MessageOutbox, Registration, Revision
from .events import effective_status, public_view_fields

STATUS_LABEL = {"draft": "筹备中", "published": "报名中", "closed": "报名已截止", "ended": "已结束", "cancelled": "已取消"}


def reminder_stats(db: Session, ev: Event, kind: str) -> dict:
    rows = db.execute(select(MessageOutbox.registration_id, MessageOutbox.status, MessageOutbox.schedule_version)
                      .where(MessageOutbox.event_id == ev.id, MessageOutbox.kind == kind)).all()
    live = [r for r in rows if r.status not in ("superseded", "cancelled")]
    targets = {r.registration_id for r in live}
    delivered = {r.registration_id for r in live if r.status == "delivered"}
    accepted = {r.registration_id for r in live if r.status in ("accepted", "delivered")}
    failed = {r.registration_id for r in live if r.status in ("dead", "failed")}
    return {"targets": len(targets), "delivered": len(delivered), "accepted": len(accepted), "failed": len(failed)}


def compute_stats(db: Session, ev: Event) -> dict:
    pv = public_view_fields(ev) if ev.published_snapshot else {"capacity": ev.capacity}
    status_counts = dict(db.execute(select(Registration.status, func.count()).where(Registration.event_id == ev.id)
                                    .group_by(Registration.status)).all())
    registered = status_counts.get("active", 0) + status_counts.get("purged", 0)
    arrived = db.scalar(select(func.count()).select_from(Checkin).join(Registration, Registration.id == Checkin.registration_id)
                        .where(Checkin.event_id == ev.id, Registration.status.in_(("active", "purged")))) or 0
    cats = db.execute(select(Archive.category, func.count()).where(Archive.event_id == ev.id).group_by(Archive.category)).all()
    by_cat = sorted([{"category": c, "count": n} for c, n in cats], key=lambda x: -x["count"])
    return {
        "capacity": pv["capacity"], "registered": registered, "remaining": max(0, pv["capacity"] - ev.seats_taken),
        "arrived": arrived, "absent": max(0, registered - arrived), "cancelled": status_counts.get("cancelled", 0) + status_counts.get("deleted", 0),
        "attendance_rate": (arrived / registered) if registered else None,
        "reminders": {"confirmation": reminder_stats(db, ev, "confirmation"), "reminder": reminder_stats(db, ev, "reminder")},
        "sounds": {"total": sum(b["count"] for b in by_cat), "by_category": by_cat},
    }


def suggestions(st: dict, groups: int) -> List[dict]:
    out = []
    reg, cap = st["registered"], st["capacity"]
    if reg == 0:
        out.append({"text": "本次无有效报名：提前 7 天发布并在公众号、社群同步报名链接", "basis": "报名 0 人，到场率无法计算"})
        return out
    rate = st["attendance_rate"]
    if rate is not None and rate < 0.95:
        out.append({"text": f"未到 {st['absent']} 人：行前提醒中加入“无法参加请取消”入口，释放名额给后来者",
                    "basis": f"到场率 {rate * 100:.0f}%（{st['arrived']}/{reg}）"})
    fill = reg / cap if cap else 0
    if fill >= 1:
        out.append({"text": "名额已满：下次可增开一场或开放候补登记", "basis": f"报名 {reg}/{cap}"})
    elif fill < 0.8:
        out.append({"text": "报名未满八成：提前发布并在街区商户张贴海报二维码", "basis": f"报名 {reg}/{cap}（{fill * 100:.0f}%）"})
    else:
        out.append({"text": f"余位 {st['remaining']} 个：活动前两天在社群二次推送报名链接", "basis": f"报名 {reg}/{cap}"})
    for kind, label in (("confirmation", "报名确认"), ("reminder", "行前提醒")):
        r = st["reminders"][kind]
        if r["targets"] and r["delivered"] < r["targets"]:
            out.append({"text": f"{label}有 {r['targets'] - r['delivered']} 人未确认送达：核对联系方式格式并检查失败队列",
                        "basis": f"{label}送达 {r['delivered']}/{r['targets']}（本地收件器回执）"})
    cats = st["sounds"]["by_category"]
    if cats:
        low = cats[-1]
        if len(cats) > 1 and low["count"] < cats[0]["count"] / 2:
            out.append({"text": f"「{low['category']}」偏少：下次在流程中为它预留专门环节",
                        "basis": f"{low['category']} {low['count']} 份，{cats[0]['category']} {cats[0]['count']} 份"})
        if groups and st["sounds"]["total"] / max(groups, 1) >= 5:
            out.append({"text": "为成果分享多留 10 分钟，每组挑 1 份代表作品分享",
                        "basis": f"共 {st['sounds']['total']} 份 / {groups} 组 ≈ {st['sounds']['total'] / groups:.0f} 份每组"})
    else:
        out.append({"text": "现场未归档作品：在签到台安排专人收集", "basis": "归档 0 份"})
    return out


def rules_review(st: dict, groups: int) -> str:
    """Rules-template review: restates the computed numbers only (no narrative about what happened)."""
    if not st["registered"]:
        return ""
    rate = st["attendance_rate"]
    parts = [f"报名 {st['registered']} 人，到场 {st['arrived']} 人"]
    if rate is not None:
        parts[-1] += f"（到场率 {rate * 100:.0f}%）"
    if groups and st["arrived"]:
        parts.append(f"分成 {min(groups, st['arrived'])} 组")
    if st["sounds"]["total"]:
        parts.append(f"归档 {st['sounds']['total']} 份")
    return "，".join(parts) + "。"


def stats_hash(st: dict) -> str:
    return hashlib.sha256(json.dumps(st, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def summary_facts(rep: dict) -> dict:
    """The only data sent to the model for a summary: event facts + aggregate counts. No names or contacts."""
    st = rep["stats"]
    rate = st["attendance_rate"]
    return {
        "活动": rep["event"]["title"], "时间": rep["when"], "地点": rep["event"]["location"],
        "名额": st["capacity"], "报名": st["registered"], "到场": st["arrived"], "未到": st["absent"], "取消": st["cancelled"],
        "到场率%": None if rate is None else round(rate * 100),
        "报名确认送达": f"{st['reminders']['confirmation']['delivered']}/{st['reminders']['confirmation']['targets']}",
        "行前提醒送达": f"{st['reminders']['reminder']['delivered']}/{st['reminders']['reminder']['targets']}"
                      + ("" if rep.get("reminder_due_passed", True) else "（还没到发送时间：系统在活动前一天 14:00 自动发送）"),
        "活动状态": STATUS_LABEL.get(rep.get("event_status"), rep.get("event_status") or ""),
        "归档总数": st["sounds"]["total"], "归档分类": {c["category"]: c["count"] for c in st["sounds"]["by_category"]},
        "分组数": rep.get("groups") or 0,
    }


def _norm(n: str) -> str:
    if "." in n:
        n = n.rstrip("0").rstrip(".")
    return n.lstrip("0") or "0"


def _allowed_numbers(facts: dict) -> set:
    nums = set()
    for m in re.findall(r"\d+(?:\.\d+)?", json.dumps(facts, ensure_ascii=False)):
        nums.add(_norm(m))
    for n in range(0, 11):  # small counting words in advice ("多留 10 分钟", "每组 1 份") are allowed
        nums.add(str(n))
    return nums


def summary_validator(facts: dict):
    allowed = _allowed_numbers(facts)

    def validate(raw: Any) -> Tuple[Optional[dict], List[str]]:
        from . import llm
        if not isinstance(raw, dict) or not isinstance(raw.get("review_text"), str) or not isinstance(raw.get("suggestions"), list):
            return None, ['必须输出 {"review_text": string, "suggestions": [{"text": string, "basis": string}]}']
        review = raw["review_text"].strip()
        sugg = [{"text": str(x.get("text", "")).strip(), "basis": str(x.get("basis", "")).strip()}
                for x in raw["suggestions"] if isinstance(x, dict)]
        errs = []
        if not 30 <= len(review) <= 300:
            errs.append(f"review_text 长度 {len(review)} 字，应在 30–300 字")
        if facts["报名"] and str(facts["到场"]) not in review:
            errs.append(f"review_text 必须写明到场人数 {facts['到场']}")
        if facts["到场率%"] is not None and f"{facts['到场率%']}%" not in review:
            errs.append(f"review_text 必须写明到场率 {facts['到场率%']}%")
        if not 2 <= len(sugg) <= 5:
            errs.append(f"suggestions 应为 2–5 条，现在 {len(sugg)} 条")
        for i, s in enumerate(sugg, 1):
            if not s["text"] or len(s["text"]) > 60 or len(s["basis"]) > 60:
                errs.append(f"第 {i} 条建议的 text 必填且不超过 60 字，basis 不超过 60 字")
        texts = [review] + [s["text"] for s in sugg] + [s["basis"] for s in sugg]
        for t in texts:
            if llm.EMAIL_RE.search(t) or llm.MOBILE_RE.search(t):
                errs.append("小结里出现了手机号或邮箱")
                break
        bad = sorted({_norm(n) for t in texts for n in re.findall(r"\d+(?:\.\d+)?", t)} - allowed)
        if bad:
            errs.append("出现了统计数据里没有的数字：" + "、".join(bad[:8]) + "（只能使用给定的统计数字）")
        return {"review_text": review, "suggestions": sugg}, errs
    return validate


def build_report(db: Session, ev: Event) -> dict:
    st = compute_stats(db, ev)
    rev = db.scalar(select(Revision).where(Revision.event_id == ev.id).order_by(Revision.no.desc()).limit(1))
    groups = rev.plan["groups"]["count"] if rev else 0
    pv = public_view_fields(ev) if ev.published_snapshot else {"title": ev.title, "start_at": ev.start_at, "end_at": ev.end_at, "location": ev.location}
    now = now_for(db, ev.space_id)
    status = effective_status(ev, now)
    h = stats_hash(st)
    saved = ev.summary_ai if isinstance(ev.summary_ai, dict) else {}
    ai = saved if saved.get("review_text") is not None and saved.get("stats_hash") == h else None
    failed = saved.get("failed") if (saved.get("failed") or {}).get("stats_hash") == h else None
    if ai:
        source = {"engine": "llm", "label": f"AI 生成 · {ai.get('model') or '大模型'}", "llm": ai.get("llm")}
        auto_review, sugg = ai["review_text"], ai["suggestions"]
    else:
        source = {"engine": "rules", "label": "规则模板（离线，非大模型）", "llm": None,
                  "stale_ai": saved.get("review_text") is not None,  # numbers changed since the model wrote it
                  "ai_error": failed["message"] if failed else None}
        auto_review, sugg = rules_review(st, groups), suggestions(st, groups)
    return {
        "event": {"id": ev.id, "slug": ev.slug, "title": pv["title"], "subtitle": ev.subtitle, "start_at": iso(pv["start_at"]),
                  "end_at": iso(pv["end_at"]), "location": pv["location"], "capacity": st["capacity"], "status": status},
        "stats": st,
        "review_text": ev.review_text if ev.review_text is not None else auto_review,
        "review_edited": ev.review_text is not None,
        "next_actions": ev.next_actions if ev.next_actions is not None else [],
        "suggestions": sugg,
        "summary_source": source, "groups": groups,
        "generated_at": iso(now),
        "when": fmt_range(pv["start_at"], pv["end_at"], ev.timezone),
        "status_label": STATUS_LABEL.get(status, status),
        "generated_label": f"{local(now):%Y.%m.%d %H:%M}",
        "reminder_due_passed": now >= reminder_due(pv["start_at"], ev.timezone),
        "event_status": status,
    }
