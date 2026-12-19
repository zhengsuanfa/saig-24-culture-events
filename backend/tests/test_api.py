"""API contract tests through the real ASGI app (TestClient): envelope, auth,
ownership, validation, files, public/private separation."""
import hashlib
import io
import uuid

import pytest

from app.services.demo import wav_bytes
from conftest import worker_drain

pytestmark = pytest.mark.usefixtures("sink")
V = "/api/v1"


def test_health_ready_openapi(client):
    assert client.get(f"{V}/health").json()["status"] == "ok"
    rd = client.get(f"{V}/ready").json()
    assert set(rd["checks"]) >= {"database", "migrations", "worker", "mailbox", "llm", "sms", "fonts", "storage"}
    assert rd["checks"]["llm"]["status"] == "unconfigured" and rd["checks"]["sms"]["status"] == "sandbox"
    paths = client.get(f"{V}/openapi.json").json()["paths"]
    for p in ["/api/v1/events", "/api/v1/events/{event_id}/plan", "/api/v1/events/{event_id}/materials", "/api/v1/events/{event_id}/publish",
              "/api/v1/public/events/{slug}", "/api/v1/public/events/{slug}/registrations", "/api/v1/public/events/{slug}/cancel",
              "/api/v1/events/{event_id}/checkins", "/api/v1/events/{event_id}/notifications", "/api/v1/jobs/{job_id}",
              "/api/v1/events/{event_id}/report", "/api/v1/events/{event_id}/export", "/api/v1/health", "/api/v1/ready"]:
        assert p in paths, p


def test_error_envelope_and_request_id(client):
    r = client.get(f"{V}/events", headers={"X-Request-ID": "rid-test-1"})
    assert r.status_code == 401 and r.headers["X-Request-ID"] == "rid-test-1"
    e = r.json()["error"]
    assert e["code"] == "UNAUTHORIZED" and e["requestId"] == "rid-test-1"
    assert client.get(f"{V}/events", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get(f"{V}/nope").json()["error"]["code"] == "NOT_FOUND"


def test_login(client):
    assert client.post(f"{V}/auth/login", json={"username": "linqing", "password": "wrong"}).status_code == 401
    r = client.post(f"{V}/auth/login", json={"username": "linqing", "password": "pytest-pass"})
    assert r.status_code == 200 and r.json()["space"]["id"] == "org_moyi"
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    evs = client.get(f"{V}/events", headers=h).json()
    assert evs and all(e["seats_taken"] == 0 for e in evs)  # org space never contains synthetic registrations
    assert client.post(f"{V}/demo/sessions/org_moyi/clock", json={"preset": "reminder"}, headers=h).status_code == 403


def test_cross_space_isolation(client, demo):
    other = client.post(f"{V}/demo/sessions").json()
    oh = {"Authorization": f"Bearer {other['token']}"}
    for path in [f"/events/{demo['event_id']}", f"/events/{demo['event_id']}/registrations", f"/events/{demo['event_id']}/notifications",
                 f"/events/{demo['event_id']}/report", f"/events/{demo['event_id']}/plan"]:
        assert client.get(V + path, headers=oh).status_code == 404, path
    assert client.get(f"{V}/events/{demo['event_id']}/export", params={"reason": "越权"}, headers=oh).status_code == 404
    assert client.post(f"{V}/demo/sessions/{demo['demo_id']}/reset", json={"confirm": True}, headers=oh).status_code == 403
    assert client.post(f"{V}/judge/runs", json={"demo_id": demo["demo_id"], "case_ids": ["24-03"]}, headers=oh).status_code == 403
    job = client.post(f"{V}/events/{demo['event_id']}/plan", json={"engine": "rules"}, headers=demo["h"]).json()
    assert client.get(f"{V}/jobs/{job['id']}", headers=oh).status_code == 404


def test_event_validation(client, demo):
    base = {"title": "测试活动", "start_at": "2026-12-26T14:00:00+08:00", "end_at": "2026-12-26T13:00:00+08:00", "location": "江岸区某地",
            "fee_cents": 0, "capacity": 10}
    r = client.post(f"{V}/events", json=base, headers=demo["h"])
    assert r.status_code == 422 and "end_at" in r.json()["error"]["details"]
    r = client.post(f"{V}/events", json=dict(base, end_at="2026-12-26T16:00:00"), headers=demo["h"])
    assert r.status_code == 422
    r = client.post(f"{V}/events", json=dict(base, end_at="2026-12-26T16:00:00+08:00", capacity=0), headers=demo["h"])
    assert r.status_code == 422 and "capacity" in r.json()["error"]["details"]
    r = client.post(f"{V}/events", json=dict(base, end_at="2026-12-26T16:00:00+08:00", hacker=1), headers=demo["h"])
    assert r.status_code == 422
    assert client.patch(f"{V}/events/{demo['event_id']}", json={"capacity": 3}, headers=demo["h"]).status_code == 422  # < seats taken


def test_new_theme_plan_generation_and_llm_unconfigured(client, demo):
    ev = client.post(f"{V}/events", headers=demo["h"], json={
        "title": "江汉关钟声夜读会", "theme": "在江汉关附近共读城市散文并朗读分享", "start_at": "2026-12-27T19:00:00+08:00",
        "end_at": "2026-12-27T21:00:00+08:00", "location": "江岸区沿江大道", "fee_cents": 2000, "capacity": 30, "budget_cents": 50000,
        "equipment": {"扩音器": 1}, "owners": ["周舟", "方圆", "夏天"], "checkin_time": "18:45"}).json()
    assert client.post(f"{V}/events/{ev['id']}/plan", json={"engine": "llm"}, headers=demo["h"]).json()["error"]["code"] == "UNCONFIGURED"
    job = client.post(f"{V}/events/{ev['id']}/plan", json={"engine": "rules"}, headers=demo["h"]).json()
    worker_drain(1)
    assert client.get(f"{V}/jobs/{job['id']}", headers=demo["h"]).json()["status"] == "succeeded"
    plan = client.get(f"{V}/events/{ev['id']}/plan", headers=demo["h"]).json()["revision"]
    assert plan["validation"]["ok"] and plan["plan"]["timeline"][0]["time"] == "18:45"
    assert "共读" in " ".join(t["title"] for t in plan["plan"]["timeline"]) and plan["engine_label"].startswith("规则引擎")
    # manual edit → validated new revision; broken edit rejected
    p = plan["plan"]
    p["timeline"][1]["title"] = "开场与分组（人工调整）"
    r = client.put(f"{V}/events/{ev['id']}/plan", json={"plan": p, "note": "改标题"}, headers=demo["h"])
    assert r.status_code == 200 and r.json()["no"] == 2 and r.json()["source"] == "manual"
    bad = dict(p, timeline=[])
    assert client.put(f"{V}/events/{ev['id']}/plan", json={"plan": bad}, headers=demo["h"]).status_code == 422
    pid = p["prep"][0]["id"]
    r = client.patch(f"{V}/events/{ev['id']}/plan/prep/{pid}", json={"done": True}, headers=demo["h"]).json()
    assert r["plan"]["prep"][0]["done"] is True
    assert client.post(f"{V}/events/{ev['id']}/plan/revisions/1/restore", headers=demo["h"]).json()["no"] == 3


def test_materials_download_real_bytes(client, demo):
    m = client.get(f"{V}/events/{demo['event_id']}/materials", headers=demo["h"]).json()
    kinds = {i["kind"]: i for i in m["items"]}
    assert {"poster_png", "poster_pdf", "qr_png"} <= set(kinds) and not m["stale"]
    for k, mime in (("poster_png", "image/png"), ("poster_pdf", "application/pdf")):
        r = client.get(V + kinds[k]["download_url"], headers=demo["h"])
        assert r.status_code == 200 and r.headers["content-type"].startswith(mime)
        assert hashlib.sha256(r.content).hexdigest() == r.headers["X-Content-SHA256"] == kinds[k]["sha256"]
        assert kinds[k]["filename"] in r.headers["content-disposition"]
    assert "14:00" in m["copy"]["wechat"] and m["register_url"] in m["copy"]["wechat"]
    r = client.put(f"{V}/events/{demo['event_id']}/materials/copy", json={"channel": "wechat", "text": "没有时间地点的文案"}, headers=demo["h"])
    assert r.status_code == 422 and "date" in r.json()["error"]["details"]["missing"]
    assert client.get(f"{V}/public/events/{demo['slug']}/poster.png").status_code == 200


def test_public_registration_rules(client, demo):
    slug = demo["slug"]
    pub = client.get(f"{V}/public/events/{slug}").json()
    assert pub["remaining"] == 4 and pub["registration_open"] and "仅用于" in pub["consent_text"]
    assert "owners" not in pub and "seats_taken" not in pub
    body = {"alias": "新人", "contact": "13800138000", "consent": True, "remind": True}
    r = client.post(f"{V}/public/events/{slug}/registrations", json=body)
    assert r.status_code == 400 and r.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    k = lambda: {"Idempotency-Key": uuid.uuid4().hex}  # noqa: E731
    r = client.post(f"{V}/public/events/{slug}/registrations", json=dict(body, alias="", contact="123"), headers=k())
    assert r.status_code == 422 and set(r.json()["error"]["details"]) == {"alias", "contact"}
    r = client.post(f"{V}/public/events/{slug}/registrations", json=dict(body, consent=False), headers=k())
    assert r.json()["error"]["code"] == "CONSENT_REQUIRED"
    r = client.post(f"{V}/public/events/{slug}/registrations", json=body, headers=k())
    assert r.status_code == 201 and r.json()["contact_masked"] == "138****8000" and r.json()["remaining"] == 3
    r = client.post(f"{V}/public/events/{slug}/registrations", json=dict(body, contact="+86 138-0013-8000"), headers=k())
    assert r.json()["error"]["code"] == "DUPLICATE"
    worker_drain(2)
    items = client.get(f"{V}/events/{demo['event_id']}/notifications", params={"page_size": 200}, headers=demo["h"]).json()["items"]
    sms = [i for i in items if i["channel"] == "sms"]
    assert sms and all(i["provider"] == "sms-sandbox" and i["sandbox"] for i in sms)
    # deadline passes → closed
    client.post(f"{V}/demo/sessions/{demo['demo_id']}/clock", json={"preset": "start"}, headers=demo["h"])
    r = client.post(f"{V}/public/events/{slug}/registrations", json=dict(body, contact="13900139000"), headers=k())
    assert r.json()["error"]["code"] == "DEADLINE_PASSED"
    assert client.get(f"{V}/public/events/{slug}").json()["closed_reason"] == "deadline"


def test_db_write_lock_timeout_is_busy_and_retryable_not_internal(client, demo, monkeypatch):
    """Overload: when SQLite's busy_timeout elapses while queueing for the write lock, the client gets a
    retryable 503 BUSY (with Retry-After and requestId), not a 500 — and nothing was written."""
    import sqlite3

    from sqlalchemy.exc import OperationalError

    from app.routers import public as public_router

    slug = demo["slug"]
    before = client.get(f"{V}/public/events/{slug}").json()["remaining"]

    def locked(*a, **kw):
        raise OperationalError("BEGIN IMMEDIATE", {}, sqlite3.OperationalError("database is locked"))

    monkeypatch.setattr(public_router.regsvc, "register", locked)
    body = {"alias": "高峰", "contact": "peak@example.invalid", "consent": True, "remind": True}
    r = client.post(f"{V}/public/events/{slug}/registrations", json=body, headers={"Idempotency-Key": uuid.uuid4().hex, "X-Request-ID": "rid-busy"})
    assert r.status_code == 503 and r.headers["Retry-After"] == "2"
    e = r.json()["error"]
    assert e["code"] == "BUSY" and e["requestId"] == "rid-busy" and "未生效" in e["message"]
    monkeypatch.undo()
    assert client.get(f"{V}/public/events/{slug}").json()["remaining"] == before


def test_export_audit_and_masking(client, demo):
    assert client.get(f"{V}/events/{demo['event_id']}/export", headers=demo["h"]).status_code == 422
    r = client.get(f"{V}/events/{demo['event_id']}/export", params={"reason": "现场签到"}, headers=demo["h"])
    assert r.status_code == 200 and "te***@example.invalid" in r.text and "test01@example.invalid" not in r.text
    assert hashlib.sha256(r.content).hexdigest() == r.headers["X-Content-SHA256"]
    log = client.get(f"{V}/events/{demo['event_id']}/audit", headers=demo["h"]).json()["items"]
    assert any(a["action"] == "registration.export" and "现场签到" in a["detail"] for a in log)
    regs = client.get(f"{V}/events/{demo['event_id']}/registrations", params={"page_size": 100}, headers=demo["h"]).text
    assert "test01@example.invalid" not in regs


def test_archive_upload_sniffing(client, demo):
    url = f"{V}/events/{demo['event_id']}/archives"
    r = client.post(url, data={"category": "风声"}, files={"file": ("fake.mp3", b"this is not audio", "audio/mpeg")}, headers=demo["h"])
    assert r.status_code == 415 and r.json()["error"]["code"] == "UNSUPPORTED_MEDIA"
    r = client.post(url, data={"category": "风声"}, files={"file": ("big.wav", b"RIFF" + b"\0" * (9 * 1024 * 1024), "audio/wav")}, headers=demo["h"])
    assert r.status_code == 413
    r = client.post(url, data={"category": "风声"}, files={"file": ("wind.wav", wav_bytes(330, 500), "application/octet-stream")}, headers=demo["h"])
    assert r.status_code == 201 and r.json()["duration_ms"] == 500


def test_checkin_idempotent_and_report(client, demo):
    lst = client.get(f"{V}/events/{demo['event_id']}/registrations", params={"page_size": 1}, headers=demo["h"]).json()["items"][0]
    a = client.post(f"{V}/events/{demo['event_id']}/checkins", json={"receipt_code": lst["receipt_code"].lower()}, headers=demo["h"]).json()
    b = client.post(f"{V}/events/{demo['event_id']}/checkins", json={"registration_id": lst["id"]}, headers=demo["h"]).json()
    assert a["created"] is True and b["created"] is False
    r = client.post(f"{V}/demo/sessions/{demo['demo_id']}/fixture-checkins", headers=demo["h"]).json()
    rep = client.get(f"{V}/events/{demo['event_id']}/report", headers=demo["h"]).json()["stats"]
    manual_extra = 1 if lst["alias"] in ("访客19", "访客20") else 0  # fixture marks 19/20 as not signed in
    assert rep["arrived"] == 18 + manual_extra and r["checked_in"] == 18 - (1 - manual_extra)
    assert rep["sounds"]["total"] == sum(x["count"] for x in rep["sounds"]["by_category"])
    job = client.post(f"{V}/events/{demo['event_id']}/report/pdf", headers=demo["h"]).json()
    worker_drain(1)
    j = client.get(f"{V}/jobs/{job['id']}", headers=demo["h"]).json()
    assert j["status"] == "succeeded"
    pdf = client.get(V + j["result"]["material"]["download_url"], headers=demo["h"]).content
    from pypdf import PdfReader
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 1


def test_public_summary_has_no_pii(client, demo):
    client.post(f"{V}/demo/sessions/{demo['demo_id']}/fixture-checkins", headers=demo["h"])
    s = client.get(f"{V}/public/events/{demo['slug']}/summary").text
    p = client.get(f"{V}/public/events/{demo['slug']}/summary.pdf")
    from app.judge.runner import pdf_text
    t = pdf_text(p.content)
    for needle in ("test01@example.invalid", "访客01", "te***"):
        assert needle not in s and needle not in t
    import json as _json
    assert set(_json.loads(s)["summary_source"]) == {"engine", "label"}  # no model trace / failure detail in public


def test_judge_cases_catalogue(client):
    d = client.get(f"{V}/judge/cases").json()
    assert [c["id"] for c in d["cases"]] == [f"24-0{i}" for i in range(1, 9)] and sum(s[1] for s in d["scores"]) == 100


def test_rate_limit_and_demo_llm_calls_are_not_capped(client, demo, monkeypatch):
    """429 RATE_LIMITED on public registration bursts. Demo spaces have no model-call quota:
    repeated plan/copy model generations are all accepted (only counted)."""
    import dataclasses
    from app import config, ratelimit
    from app.db import session_scope
    from app.models import Space
    ratelimit.reset()
    tight = dataclasses.replace(config.get_settings(), register_rate_per_min=3)
    monkeypatch.setattr(config, "get_settings", lambda: tight)
    import app.routers.public as public_router
    monkeypatch.setattr(public_router, "get_settings", lambda: tight, raising=False)
    codes = []
    for i in range(5):
        r = client.post(f"/api/v1/public/events/{demo['slug']}/registrations",
                        json={"alias": f"限流{i}", "contact": f"rl{i}@example.invalid", "consent": True},
                        headers={"Idempotency-Key": f"rl-{demo['slug']}-{i}"})
        codes.append(r.status_code)
    assert codes[:3] == [201, 201, 201]
    assert codes[3:] == [429, 429]
    last = client.post(f"/api/v1/public/events/{demo['slug']}/registrations",
                       json={"alias": "x", "contact": "rlx@example.invalid", "consent": True}, headers={"Idempotency-Key": "rl-x"})
    assert last.json()["error"]["code"] == "RATE_LIMITED" and last.json()["error"]["requestId"]
    ratelimit.reset()
    # no demo LLM quota: with a (pretend-)configured gateway every request is queued as a job
    # (the jobs are not run here, so no upstream call); unconfigured stays a distinct 503.
    from app.services import llm
    h = {"Authorization": f"Bearer {demo['token']}"}
    r = client.post(f"/api/v1/events/{demo['event_id']}/plan", json={"engine": "llm"}, headers=h)
    assert r.status_code == 503 and r.json()["error"]["code"] == "UNCONFIGURED"
    monkeypatch.setattr(llm, "status", lambda **kw: {"status": "configured", "detail": "test", "model": "x"})
    with session_scope() as db:
        assert db.get(Space, demo["demo_id"]).kind == "demo"
    for i in range(6):
        path = "plan" if i % 2 == 0 else "copy"
        r = client.post(f"/api/v1/events/{demo['event_id']}/{path}", json={"engine": "llm"}, headers=h)
        assert r.status_code == 202 and r.json()["id"].startswith("job_"), (i, r.status_code, r.text[:200])
    with session_scope() as db:
        assert db.get(Space, demo["demo_id"]).llm_calls == 6


def test_failed_poster_job_is_reported_not_left_regenerating(client, demo):
    """A title that cannot be laid out fails the materials job explicitly; the materials API exposes it."""
    from conftest import worker_drain
    h = demo["h"]
    r = client.post(f"{V}/events", json={"title": "超" * 60, "start_at": "2027-01-16T18:30:00+08:00", "end_at": "2027-01-16T20:30:00+08:00",
                                         "location": "江岸区测试活动室", "fee_cents": 0, "capacity": 10}, headers=h)
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    j = client.post(f"{V}/events/{eid}/materials", headers=h).json()
    worker_drain(3)
    assert client.get(f"{V}/jobs/{j['id']}", headers=h).json()["status"] == "failed"
    m = client.get(f"{V}/events/{eid}/materials", headers=h).json()
    assert m["last_job"]["status"] == "failed" and m["last_job"]["error"]["code"] == "RENDER_CHECK_FAILED"
    assert not [i for i in m["items"] if i["kind"] == "poster_png"]
