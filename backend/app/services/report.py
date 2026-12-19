"""Post-event one-page summary. Every number is computed from registrations,
check-ins, outbox receipts and archive rows — nothing is hard-coded."""
from __future__ import annotations

from collections import Counter
from typing import List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..clock import fmt_range, iso, local, now_for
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
        if any("风" in c["category"] for c in cats):
            wind = next(c for c in cats if "风" in c["category"])
            out.append({"text": "给录音笔加装防风罩，减少风噪对其他声音的干扰",
                        "basis": f"风声 {wind['count']} 段，占 {wind['count'] / st['sounds']['total'] * 100:.0f}%"})
        if len(cats) > 1 and low["count"] < cats[0]["count"] / 2:
            out.append({"text": f"「{low['category']}」素材偏少：下次在路线中预留专门采集点",
                        "basis": f"{low['category']} {low['count']} 段，{cats[0]['category']} {cats[0]['count']} 段"})
        if groups and st["sounds"]["total"] / max(groups, 1) >= 5:
            out.append({"text": "为集体回听多留 10 分钟，每组挑 1 段代表声音分享",
                        "basis": f"共 {st['sounds']['total']} 段 / {groups} 组 ≈ {st['sounds']['total'] / groups:.0f} 段每组"})
    else:
        out.append({"text": "现场未归档作品：在签到台安排专人收集录音/照片", "basis": "归档 0 段"})
    return out


def build_report(db: Session, ev: Event) -> dict:
    st = compute_stats(db, ev)
    rev = db.scalar(select(Revision).where(Revision.event_id == ev.id).order_by(Revision.no.desc()).limit(1))
    groups = rev.plan["groups"]["count"] if rev else 0
    pv = public_view_fields(ev) if ev.published_snapshot else {"title": ev.title, "start_at": ev.start_at, "end_at": ev.end_at, "location": ev.location}
    now = now_for(db, ev.space_id)
    status = effective_status(ev, now)
    default_review = ""
    if st["registered"]:
        default_review = (f"{st['arrived']} 人到场" + (f"，分成 {min(groups, st['arrived'])} 组" if groups and st['arrived'] else "")
                          + (f"，共采集 {st['sounds']['total']} 段声音" if st['sounds']['total'] else "")
                          + "。回到起点后，大家在地图上标出声源，拼成一张声音地图。")
    return {
        "event": {"id": ev.id, "slug": ev.slug, "title": pv["title"], "subtitle": ev.subtitle, "start_at": iso(pv["start_at"]),
                  "end_at": iso(pv["end_at"]), "location": pv["location"], "capacity": st["capacity"], "status": status},
        "stats": st,
        "review_text": ev.review_text if ev.review_text is not None else default_review,
        "review_edited": ev.review_text is not None,
        "next_actions": ev.next_actions if ev.next_actions is not None else [],
        "suggestions": suggestions(st, groups),
        "generated_at": iso(now),
        "when": fmt_range(pv["start_at"], pv["end_at"], ev.timezone),
        "status_label": STATUS_LABEL.get(status, status),
        "generated_label": f"{local(now):%Y.%m.%d %H:%M}",
    }
