"""Executes the 8 evaluation cases against the REAL running API over HTTP.

Each case runs in its own freshly loaded sandbox space (same loader as a demo
session), so cases never disturb each other or the judge's demo. The runner
only *observes* (raw); scoring happens afterwards in verdict.py, which is the
only place that reads expected values. Business code never sees expectations.
"""
from __future__ import annotations

import io
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import httpx

from ..config import get_settings
from ..db import session_scope, utcnow
from ..deps import issue_token
from ..models import DemoMaterial, JudgeRun, Space, User
from ..security import mask_text
from ..services import demo as demosvc
from . import verdict


class CaseCtx:
    def __init__(self, case_id: str, token: str, space_id: str, event_id: str, slug: str):
        self.case_id, self.token, self.space_id, self.event_id, self.slug = case_id, token, space_id, event_id, slug
        self.steps: List[dict] = []
        self.artifacts: List[dict] = []
        s = get_settings()
        self.client = httpx.Client(base_url=s.self_base_url + "/api/v1", timeout=60)

    def call(self, method: str, path: str, auth: bool = True, token: Optional[str] = None, record: bool = True, **kw) -> httpx.Response:
        headers = kw.pop("headers", {})
        if auth:
            headers["Authorization"] = f"Bearer {token or self.token}"
        t0 = time.time()
        at = datetime.now(timezone.utc).isoformat()
        r = self.client.request(method, path, headers=headers, **kw)
        ms = int((time.time() - t0) * 1000)
        if record:
            ct = r.headers.get("content-type", "")
            if "json" in ct:
                body = mask_text(json.dumps(r.json(), ensure_ascii=False))[:1200]
            else:
                body = f"<{ct or 'binary'} {len(r.content)} bytes sha256={r.headers.get('x-content-sha256', '')[:16]}…>"
            self.steps.append({"at": at, "method": method, "path": path, "status": r.status_code, "ms": ms, "response": body})
        return r

    def wait_job(self, job_id: str, timeout: float = 60) -> dict:
        t0 = time.time()
        while time.time() - t0 < timeout:
            j = self.call("GET", f"/jobs/{job_id}", record=False).json()
            if j["status"] in ("succeeded", "failed"):
                self.steps.append({"at": datetime.now(timezone.utc).isoformat(), "method": "GET", "path": f"/jobs/{job_id}",
                                   "status": 200, "ms": int((time.time() - t0) * 1000), "response": mask_text(json.dumps(j, ensure_ascii=False))[:600]})
                return j
            time.sleep(0.4)
        raise TimeoutError(f"任务 {job_id} 超时（worker 是否在运行？）")

    def wait_until(self, fn: Callable[[], Any], timeout: float = 45, interval: float = 0.5):
        t0 = time.time()
        last = None
        while time.time() - t0 < timeout:
            last = fn()
            if last:
                return last
            time.sleep(interval)
        return last

    def register(self, slug: str, row: dict, key: Optional[str] = None, record: bool = True) -> httpx.Response:
        body = {"alias": row.get("alias", ""), "contact": row.get("contact", ""), "consent": str(row.get("consent", "")).lower() == "true", "remind": True}
        return self.call("POST", f"/public/events/{slug}/registrations", auth=False, record=record, json=body,
                         headers={"Idempotency-Key": key or f"judge-{uuid.uuid4().hex}"})

    def download(self, path: str, name: str) -> bytes:
        r = self.call("GET", path)
        r.raise_for_status()
        self.artifacts.append({"name": name, "url": path, "sha256": r.headers.get("x-content-sha256", ""), "size": len(r.content)})
        return r.content


def make_sandbox(judge_space_id: str, case_id: str, load_base: bool = True) -> CaseCtx:
    """Fresh isolated space loaded with the fixture event (+20 base registrations)."""
    with session_scope() as db:
        sp = demosvc.new_space(db)
        sp.name = f"用例沙箱 {case_id}"
        for m in db.query(DemoMaterial).filter(DemoMaterial.space_id == judge_space_id).all():
            db.add(DemoMaterial(space_id=sp.id, kind=m.kind, filename=m.filename, content=m.content))
        user = db.query(User).filter(User.space_id == sp.id).one()
        tok = issue_token(db, user, hours=24)
        sid = sp.id
    with session_scope() as db:
        sp = db.get(Space, sid)
        # sandbox copies test registration/notification/check-in rules, not plan writing: their base plan is
        # rules-generated (labelled) so eight cases do not each wait on the model. Case 24-01 asks for the plan
        # with JUDGE_PLAN_ENGINE itself.
        if load_base:
            ev = demosvc.load_demo(db, sp, engine="rules")
        else:
            import json as _j
            ev = demosvc.build_event(db, sp, _j.loads(demosvc.read_fixture("event.json", sid, db)), publish=False, engine="rules")
        eid, slug = ev.id, ev.slug
    ctx = CaseCtx(case_id, tok, sid, eid, slug)
    ctx.steps.append({"at": datetime.now(timezone.utc).isoformat(), "method": "SETUP", "path": f"sandbox {sid}", "status": 0, "ms": 0,
                      "response": "隔离副本：载入 event.json" + (" + registrations.csv（经报名服务逐条提交）" if load_base else "（草稿，未报名）")})
    return ctx


def fixture_rows(ctx: CaseCtx, name: str) -> List[dict]:
    with session_scope() as db:
        return demosvc.csv_rows(demosvc.read_fixture(name, ctx.space_id, db))


def fixture_event(ctx: CaseCtx) -> dict:
    with session_scope() as db:
        return json.loads(demosvc.read_fixture("event.json", ctx.space_id, db))


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)


def qr_decode(png: bytes) -> Optional[str]:
    from ..qrscan import decode_qr
    return decode_qr(png)[0]


# ---- cases --------------------------------------------------------------------

def case_01(judge_space: str) -> dict:
    ctx = make_sandbox(judge_space, "24-01", load_base=False)
    evj = fixture_event(ctx)
    from ..config import get_settings, resolve_engine
    s = get_settings()
    engine = resolve_engine(s.judge_plan_engine)  # auto → the model when SAIG is configured; a model failure falls back, labelled
    r = ctx.call("POST", f"/events/{ctx.event_id}/plan", json={"engine": engine, "fallback_rules": True})
    job = ctx.wait_job(r.json()["id"], timeout=60 if engine == "rules" else s.llm_timeout * (s.llm_max_repairs + 1) + 120)
    plan = ctx.call("GET", f"/events/{ctx.event_id}/plan").json()
    rev = plan["revision"]["plan"]
    pj = ctx.call("POST", f"/events/{ctx.event_id}/plan/pdf").json()
    pjob = ctx.wait_job(pj["id"])
    text = ""
    if pjob["status"] == "succeeded":
        text = pdf_text(ctx.download(pjob["result"]["material"]["download_url"], "策划案 PDF"))
    owners = sorted({t["owner"] for t in rev["timeline"]} | {p["owner"] for p in rev["prep"]})
    raw = {"input_event": {k: evj.get(k) for k in ("title", "start", "end", "capacity", "equipment")},
           "job_status": job["status"], "engine_requested": engine, "engine": plan["revision"]["engine_label"],
           "fallback": (plan["revision"].get("llm") or {}).get("fallback_reason"), "groups": rev["groups"],
           "owners": owners, "timeline": [f"{t['time']} {t['title']}（{t['owner']}）" for t in rev["timeline"]],
           "equipment": {e["name"]: e["qty"] for e in rev["equipment"]}, "rain_plan": rev["rain_plan"], "safety_plan_count": len(rev["safety_plan"]),
           "budget_total_yuan": rev["budget"]["total_cents"] / 100, "budget_limit_yuan": rev["budget"]["limit_cents"] / 100,
           "server_checks": [f"{'✓' if c['ok'] else '✗'} {c['rule']}" for c in rev["checks"]], "validation_ok": plan["revision"]["validation"]["ok"],
           "pdf_has_sections": all(k in text for k in ("执行节点", "设备清单", "预算", "雨天预案", "安全预案"))}
    return {"ctx": ctx, "raw": raw}


def case_02(judge_space: str) -> dict:
    ctx = make_sandbox(judge_space, "24-02")
    orig = ctx.call("GET", f"/events/{ctx.event_id}").json()
    copy = ctx.call("POST", f"/events/{ctx.event_id}/duplicate").json()
    cid, cslug = copy["id"], copy["slug"]
    pub = ctx.call("POST", f"/events/{cid}/publish").json()
    ctx.wait_job(pub["materials_job"]["id"])
    for i in range(2):
        ctx.register(cslug, {"alias": f"副本访客{i + 1}", "contact": f"copy{i + 1}@example.invalid", "consent": "true"})
    before = ctx.call("GET", f"/events/{cid}/notifications", params={"kind": "reminder"}).json()
    bad = ctx.call("PATCH", f"/events/{cid}", json={"start_at": "2026-12-26T15:00:00+08:00", "end_at": "2026-12-26T14:30:00+08:00"})
    patched = ctx.call("PATCH", f"/events/{cid}", json={"start_at": "2026-12-26T15:00:00+08:00"}).json()
    public_before = ctx.call("GET", f"/public/events/{cslug}", auth=False).json()
    pub2 = ctx.call("POST", f"/events/{cid}/publish").json()
    mjob = ctx.wait_job(pub2["materials_job"]["id"])
    public_after = ctx.call("GET", f"/public/events/{cslug}", auth=False).json()
    mats = ctx.call("GET", f"/events/{cid}/materials").json()
    items = {m["kind"]: m for m in mats["items"]}
    pdf = ctx.download(items["poster_pdf"]["download_url"], "改期后海报 PDF")
    png = ctx.download(items["poster_png"]["download_url"], "改期后海报 PNG")
    after = ctx.call("GET", f"/events/{cid}/notifications", params={"kind": "reminder"}).json()
    orig_after = ctx.call("GET", f"/events/{ctx.event_id}").json()
    ptext = pdf_text(pdf)
    raw = {"invalid_end_status": bad.status_code, "invalid_end_code": bad.json().get("error", {}).get("code"),
           "needs_republish_after_edit": patched["needs_republish"], "pending_changes": patched["pending_changes"],
           "end_after_edit": patched["end_at"], "public_start_before_republish": public_before["start_at"],
           "public_start_after": public_after["start_at"], "public_end_after": public_after["end_at"],
           "schedule_version": pub2["event"]["schedule_version"], "superseded": pub2["superseded"], "scheduled_new": pub2["scheduled"],
           "materials_job": mjob["status"], "materials_stale": mats["stale"],
           "poster_pdf_has_new_time": "15:00–17:00" in ptext, "poster_pdf_has_old_time": "14:00–16:00" in ptext,
           "copy_has_new_time": "15:00" in mats["copy"]["wechat"], "qr_decoded": qr_decode(png), "register_url": mats["register_url"],
           "reminder_status_counts": {s: sum(1 for i in after["items"] if i["status"] == s) for s in {i["status"] for i in after["items"]}},
           "reminder_versions": sorted({i["schedule_version"] for i in after["items"] if i["status"] != "superseded"}),
           "reminder_due_at": after["reminder_due_at"], "reminders_before": before["stats"]["reminder"]["total"],
           "original_start_unchanged": orig_after["start_at"] == orig["start_at"]}
    return {"ctx": ctx, "raw": raw}


def case_03(judge_space: str) -> dict:
    ctx = make_sandbox(judge_space, "24-03")
    before = ctx.call("GET", f"/public/events/{ctx.slug}", auth=False).json()
    conf_before = ctx.call("GET", f"/events/{ctx.event_id}/notifications", params={"kind": "confirmation"}).json()["stats"]["confirmation"]["total"]
    results = []
    for row in fixture_rows(ctx, "challenge.csv")[:3]:
        r = ctx.register(ctx.slug, row)
        results.append({"alias": row["alias"], "status": r.status_code, "code": r.json().get("error", {}).get("code") if r.status_code >= 400 else "CREATED"})
    after = ctx.call("GET", f"/public/events/{ctx.slug}", auth=False).json()
    regs = ctx.call("GET", f"/events/{ctx.event_id}/registrations", params={"page_size": 100}).json()
    conf_after = ctx.call("GET", f"/events/{ctx.event_id}/notifications", params={"kind": "confirmation"}).json()["stats"]["confirmation"]["total"]
    raw = {"registered_base": regs["total"], "remaining_before": before["remaining"], "challenge_results": results,
           "remaining_after": after["remaining"], "active_after": regs["total"], "confirmations_before": conf_before, "confirmations_after": conf_after}
    return {"ctx": ctx, "raw": raw}


def case_04(judge_space: str) -> dict:
    ctx = make_sandbox(judge_space, "24-04")
    cands = [r for r in fixture_rows(ctx, "challenge.csv") if r.get("expected") in ("accepted", "full")] or fixture_rows(ctx, "challenge.csv")[3:]
    barrier = threading.Barrier(len(cands))

    def fire(row):
        barrier.wait()
        return ctx.register(ctx.slug, row)

    with ThreadPoolExecutor(max_workers=len(cands)) as ex:
        rs = list(ex.map(fire, cands))
    codes = [r.status_code if r.status_code < 400 else r.json()["error"]["code"] for r in rs]
    pub = ctx.call("GET", f"/public/events/{ctx.slug}", auth=False).json()
    regs = ctx.call("GET", f"/events/{ctx.event_id}/registrations", params={"page_size": 1}).json()
    # idempotent network retry: same key twice → one registration
    key = f"retry-{uuid.uuid4().hex}"
    c2 = ctx.call("POST", f"/events/{ctx.event_id}/duplicate").json()
    ctx.call("PATCH", f"/events/{c2['id']}", json={"capacity": 1})
    ctx.wait_job(ctx.call("POST", f"/events/{c2['id']}/publish").json()["materials_job"]["id"])
    r1 = ctx.register(c2["slug"], {"alias": "重试者", "contact": "retry@example.invalid", "consent": "true"}, key=key)
    r2 = ctx.register(c2["slug"], {"alias": "重试者", "contact": "retry@example.invalid", "consent": "true"}, key=key)
    ctx.call("POST", f"/events/{c2['id']}/registrations/{_first_reg(ctx, c2['id'])}/cancel")
    # 50 concurrent requests for the single seat
    bar50 = threading.Barrier(50)

    def fire50(i):
        bar50.wait()
        return ctx.register(c2["slug"], {"alias": f"抢位{i:02d}", "contact": f"race{i:02d}@example.invalid", "consent": "true"}, record=False)

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=50) as ex:
        r50 = list(ex.map(fire50, range(50)))
    ms = int((time.time() - t0) * 1000)
    c50 = [r.status_code if r.status_code < 400 else r.json()["error"]["code"] for r in r50]
    ctx.steps.append({"at": datetime.now(timezone.utc).isoformat(), "method": "POST×50", "path": f"/public/events/{c2['slug']}/registrations",
                      "status": 0, "ms": ms, "response": json.dumps({str(k): c50.count(k) for k in set(c50)}, ensure_ascii=False)})
    pub2 = ctx.call("GET", f"/public/events/{c2['slug']}", auth=False).json()
    raw = {"candidates": [c["alias"] for c in cands], "results": codes, "success": codes.count(201), "full": codes.count("FULL"),
           "remaining_after": pub["remaining"], "active_registrations": regs["total"],
           "idempotent_first": r1.status_code, "idempotent_replay": r2.status_code,
           "same_receipt": r1.json().get("receipt_code") == r2.json().get("receipt_code"),
           "race50_success": c50.count(201), "race50_full": c50.count("FULL"), "race50_other": len(c50) - c50.count(201) - c50.count("FULL"),
           "race50_remaining": pub2["remaining"], "race50_ms": ms}
    return {"ctx": ctx, "raw": raw}


def _first_reg(ctx: CaseCtx, eid: str) -> str:
    return ctx.call("GET", f"/events/{eid}/registrations", params={"page_size": 1}).json()["items"][0]["id"]


def _stats(ctx: CaseCtx) -> dict:
    return ctx.call("GET", f"/events/{ctx.event_id}/notifications", params={"page_size": 200}, record=False).json()


def case_05(judge_space: str) -> dict:
    ctx = make_sandbox(judge_space, "24-05")
    n_base = ctx.call("GET", f"/events/{ctx.event_id}/registrations", params={"page_size": 1}).json()["total"]
    ok1 = ctx.wait_until(lambda: _stats(ctx)["stats"]["confirmation"]["delivered"] >= n_base)
    pre = _stats(ctx)["stats"]
    clk = ctx.call("POST", f"/demo/sessions/{ctx.space_id}/clock", json={"preset": "reminder"}).json()
    ok2 = ctx.wait_until(lambda: _stats(ctx)["stats"]["reminder"]["delivered"] >= n_base)
    # re-trigger: toggle reminders off/on and re-publish without changes, then let the worker run again
    ctx.call("PATCH", f"/events/{ctx.event_id}", json={"reminders_enabled": False})
    ctx.call("PATCH", f"/events/{ctx.event_id}", json={"reminders_enabled": True})
    rp = ctx.call("POST", f"/events/{ctx.event_id}/publish").json()
    ctx.call("POST", f"/demo/sessions/{ctx.space_id}/clock", json={"to": "2026-12-25T14:05:00+08:00"})
    time.sleep(3)
    st = _stats(ctx)
    mb = ctx.call("GET", f"/demo/sessions/{ctx.space_id}/mailbox").json()["items"]
    rem_msgs = [m for m in mb if "明天" in m["subject"]]
    conf_msgs = [m for m in mb if "报名成功" in m["subject"]]
    raw = {"base_registrations": n_base, "confirmations_ready": bool(ok1), "clock_after": clk["now"], "reminders_ready": bool(ok2),
           "confirmation": st["stats"]["confirmation"], "reminder": st["stats"]["reminder"], "republish_scheduled": rp["scheduled"],
           "mailbox_confirmations": len(conf_msgs), "mailbox_reminders": len(rem_msgs),
           "mailbox_unique_reminder_targets": len({m["to_masked"] for m in rem_msgs}),
           "mailbox_duplicate_deliveries": sum(m["duplicates"] for m in mb), "providers": sorted({m["provider"] for m in mb}),
           "pre_clock_reminders_delivered": pre["reminder"]["delivered"]}
    return {"ctx": ctx, "raw": raw}


def case_06(judge_space: str) -> dict:
    ctx = make_sandbox(judge_space, "24-06")
    f = ctx.call("POST", f"/demo/sessions/{ctx.space_id}/fault", json={"failures": 2}).json()
    ctx.call("POST", f"/demo/sessions/{ctx.space_id}/clock", json={"preset": "reminder"})

    def target():
        items = _stats(ctx)["items"]
        row = next((i for i in items if i["id"] == f.get("outbox_id")), None)
        return row if row and row["status"] == "delivered" else None

    row = ctx.wait_until(target, timeout=60)
    items = _stats(ctx)["items"]
    row = row or next((i for i in items if i["id"] == f.get("outbox_id")), {})
    rc = ctx.call("GET", f"/events/{ctx.event_id}/notifications/{f.get('outbox_id')}/receipts").json()["items"] if f.get("outbox_id") else []
    ctx.wait_until(lambda: _stats(ctx)["stats"]["reminder"]["delivered"] >= 20, timeout=30)
    mb = ctx.call("GET", f"/demo/sessions/{ctx.space_id}/mailbox").json()["items"]
    st = _stats(ctx)["stats"]
    mids = [i["message_id"] for i in _stats(ctx)["items"]]
    raw = {"fault": f, "target_status": row.get("status"), "attempts": row.get("attempts"), "last_error_kept": row.get("last_error"),
           "receipts": [f"{r['kind']}: {r['detail']}" for r in rc], "failed_attempts_logged": sum(1 for r in rc if r["kind"] == "attempt_failed"),
           "message_id": row.get("message_id"), "message_ids_unique": len(mids) == len(set(mids)),
           "mailbox_copies_of_target": sum(1 for m in mb if m["message_id"] == row.get("message_id")),
           "mailbox_duplicate_deliveries": sum(m["duplicates"] for m in mb), "reminder_stats": st["reminder"]}
    return {"ctx": ctx, "raw": raw}


def case_07(judge_space: str) -> dict:
    ctx = make_sandbox(judge_space, "24-07")
    fx = ctx.call("POST", f"/demo/sessions/{ctx.space_id}/fixture-checkins").json()
    rid = ctx.call("GET", f"/events/{ctx.event_id}/registrations", params={"status": "checked_in", "page_size": 1}).json()["items"][0]["id"]
    again = ctx.call("POST", f"/events/{ctx.event_id}/checkins", json={"registration_id": rid}).json()
    rep = ctx.call("GET", f"/events/{ctx.event_id}/report").json()
    job = ctx.wait_job(ctx.call("POST", f"/events/{ctx.event_id}/report/pdf").json()["id"])
    text = pdf_text(ctx.download(job["result"]["material"]["download_url"], "活动小结 PDF")) if job["status"] == "succeeded" else ""
    from pypdf import PdfReader
    pages = len(PdfReader(io.BytesIO(ctx.download(job["result"]["material"]["download_url"], "活动小结 PDF（页数核对）"))).pages) if job["status"] == "succeeded" else 0
    # zero-denominator branch on an empty copy
    z = ctx.call("POST", f"/events/{ctx.event_id}/duplicate").json()
    zrep = ctx.call("GET", f"/events/{z['id']}/report").json()
    zjob = ctx.wait_job(ctx.call("POST", f"/events/{z['id']}/report/pdf").json()["id"])
    st = rep["stats"]
    raw = {"fixture": fx, "repeat_checkin_created": again["created"], "registered": st["registered"], "remaining": st["remaining"],
           "arrived": st["arrived"], "absent": st["absent"], "attendance_rate": st["attendance_rate"], "sounds_total": st["sounds"]["total"],
           "sounds": {b["category"]: b["count"] for b in st["sounds"]["by_category"]}, "suggestions": [s["text"] for s in rep["suggestions"]],
           "pdf_pages": pages, "pdf_has_rate": "90%" in text, "pdf_has_total": "共 36 段" in text or "36 段" in text,
           "zero_registered": zrep["stats"]["registered"], "zero_rate": zrep["stats"]["attendance_rate"], "zero_pdf": zjob["status"]}
    return {"ctx": ctx, "raw": raw}


def case_08(judge_space: str) -> dict:
    ctx = make_sandbox(judge_space, "24-08")
    rows = fixture_rows(ctx, "registrations.csv")
    secrets_list = [r["contact"] for r in rows] + [r["alias"] for r in rows]
    pub = ctx.call("GET", f"/public/events/{ctx.slug}", auth=False).text
    summ = ctx.call("GET", f"/public/events/{ctx.slug}/summary", auth=False).text
    pdf = ctx.download(f"/public/events/{ctx.slug}/summary.pdf", "公开小结 PDF")
    ptxt = pdf_text(pdf)
    leaks = [s for s in secrets_list if s and (s in pub or s in summ or s in ptxt)]
    noauth = ctx.call("GET", f"/events/{ctx.event_id}/registrations", auth=False).status_code
    other = make_sandbox(judge_space, "24-08x", load_base=False)
    cross = ctx.call("GET", f"/events/{ctx.event_id}/registrations", token=other.token).status_code
    cross_export = ctx.call("GET", f"/events/{ctx.event_id}/export", token=other.token, params={"reason": "越权测试"}).status_code
    admin_list = ctx.call("GET", f"/events/{ctx.event_id}/registrations", params={"page_size": 100}).text
    notif = ctx.call("GET", f"/events/{ctx.event_id}/notifications", params={"page_size": 200}).text
    raw_contacts_in_admin = sum(1 for r in rows if r["contact"] in admin_list or r["contact"] in notif)
    first = json.loads(admin_list)["items"][0]
    dele = ctx.call("DELETE", f"/events/{ctx.event_id}/registrations/{first['id']}").json()
    ctx.call("POST", f"/demo/sessions/{ctx.space_id}/clock", json={"preset": "event_end"})
    early = ctx.call("POST", f"/events/{ctx.event_id}/purge")
    ctx.call("POST", f"/demo/sessions/{ctx.space_id}/clock", json={"preset": "retention"})
    purge = ctx.call("POST", f"/events/{ctx.event_id}/purge")
    after = ctx.call("GET", f"/events/{ctx.event_id}/registrations", params={"page_size": 100}).json()
    export = ctx.call("GET", f"/events/{ctx.event_id}/export", params={"reason": "到期后核对"}).text
    audit = ctx.call("GET", f"/events/{ctx.event_id}/audit").json()["items"]
    raw = {"public_leaks": leaks, "unauthenticated_status": noauth, "cross_space_status": cross, "cross_space_export_status": cross_export,
           "raw_contacts_in_admin_api": raw_contacts_in_admin, "delete_one": dele, "purge_before_retention_status": early.status_code,
           "purge_status": purge.status_code, "purged": purge.json().get("purged") if purge.status_code == 200 else None,
           "aliases_after_purge": sorted({i["alias"] for i in after["items"]}), "contacts_after_purge": sorted({i["contact_masked"] for i in after["items"]}),
           "export_rows_after_purge": max(0, export.count("\n") - 3), "audit_actions": sorted({a["action"] for a in audit})}
    return {"ctx": ctx, "raw": raw}


CASES: Dict[str, Callable[[str], dict]] = {"24-01": case_01, "24-02": case_02, "24-03": case_03, "24-04": case_04,
                                            "24-05": case_05, "24-06": case_06, "24-07": case_07, "24-08": case_08}


def run_case(judge_space: str, case_id: str, case_input: Any) -> dict:
    started = utcnow()
    t0 = time.time()
    ctx = None
    try:
        out = CASES[case_id](judge_space)
        ctx, raw, err, status = out["ctx"], out["raw"], None, "succeeded"
    except Exception as e:  # noqa: BLE001 — reported as an execution error, never as a pass
        raw, err, status = None, f"{type(e).__name__}: {str(e)[:300]}", "error"
    v = verdict.judge(case_id, raw) if raw is not None else {"checks": [], "verdict": "blocked", "basis": f"执行失败：{err}"}
    return {"case_id": case_id, "started_at": started.isoformat(), "duration_ms": int((time.time() - t0) * 1000), "status": status,
            "input": case_input, "raw": raw, "steps": ctx.steps if ctx else [], "checks": v["checks"], "verdict": v["verdict"],
            "basis": v["basis"], "artifacts": ctx.artifacts if ctx else [], "error": err,
            "evidence": "local-sink" if case_id in ("24-05", "24-06") else "real",
            "sandbox_space": ctx.space_id if ctx else None}


def start_run(run_id: str, judge_space: str, case_ids: List[str], inputs: Dict[str, Any]) -> None:
    def work():
        results = []
        for cid in case_ids:
            results.append(run_case(judge_space, cid, inputs.get(cid)))
            with session_scope() as db:
                r = db.get(JudgeRun, run_id)
                r.results, r.status = list(results), "running"
        with session_scope() as db:
            r = db.get(JudgeRun, run_id)
            r.status, r.finished_at = "succeeded", utcnow()

    threading.Thread(target=work, name=f"judge-{run_id}", daemon=True).start()
