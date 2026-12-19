"""Integration tests on the real SQLite DB, real local SMTP sink and real worker
functions: reservation under concurrency, idempotency, outbox dedupe,
reschedule supersede, retry/backoff, crash recovery, retention purge."""
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.db import session_scope, utcnow
from app.errors import AppError
from app.models import Event, MessageOutbox, Receipt, Registration, Space
from app.services import registration as regsvc
from app.worker import run_once
from conftest import worker_drain

pytestmark = pytest.mark.usefixtures("sink")


def reg(slug, alias, contact, consent=True, key=None):
    with session_scope() as db:
        return regsvc.register(db, slug, {"alias": alias, "contact": contact, "consent": consent, "remind": True}, key or uuid.uuid4().hex)


def demo_event(client, capacity=None):
    d = client.post("/api/v1/demo/sessions").json()
    h = {"Authorization": f"Bearer {d['token']}"}
    if capacity is not None:
        c = client.post(f"/api/v1/events/{d['event_id']}/duplicate", headers=h).json()
        client.patch(f"/api/v1/events/{c['id']}", json={"capacity": capacity}, headers=h)
        client.post(f"/api/v1/events/{c['id']}/publish", headers=h)
        return d, h, c["id"], c["slug"]
    return d, h, d["event_id"], d["slug"]


def test_fifty_concurrent_requests_one_seat(client):
    d, h, eid, slug = demo_event(client, capacity=1)
    barrier = threading.Barrier(50)

    def fire(i):
        barrier.wait()
        try:
            return reg(slug, f"抢{i}", f"race{i}@example.invalid")[0]
        except AppError as e:
            return e.code

    with ThreadPoolExecutor(50) as ex:
        out = list(ex.map(fire, range(50)))
    assert out.count(201) == 1 and out.count("FULL") == 49
    with session_scope() as db:
        ev = db.get(Event, eid)
        assert ev.seats_taken == 1
        assert db.scalar(select(func.count()).select_from(Registration).where(Registration.event_id == eid, Registration.status == "active")) == 1


def test_concurrent_same_contact_creates_one(client):
    d, h, eid, slug = demo_event(client, capacity=10)
    barrier = threading.Barrier(10)

    def fire(_):
        barrier.wait()
        try:
            return reg(slug, "同一人", "same@example.invalid")[0]
        except AppError as e:
            return e.code

    with ThreadPoolExecutor(10) as ex:
        out = list(ex.map(fire, range(10)))
    assert out.count(201) == 1 and out.count("DUPLICATE") == 9


def test_idempotent_retry_and_conflict(client):
    d, h, eid, slug = demo_event(client, capacity=5)
    k = "retry-key-" + uuid.uuid4().hex
    c1, r1 = reg(slug, "重试", "idem@example.invalid", key=k)
    c2, r2 = reg(slug, "重试", "idem@example.invalid", key=k)
    assert c1 == 201 and c2 == 201 and r2.get("idempotent_replay") and r1["receipt_code"] == r2["receipt_code"]
    with pytest.raises(AppError) as e:
        reg(slug, "别人", "other@example.invalid", key=k)
    assert e.value.code == "IDEMPOTENCY_CONFLICT"


def test_cancel_and_reregister_releases_seat(client):
    d, h, eid, slug = demo_event(client, capacity=1)
    _, r = reg(slug, "甲", "a@example.invalid")
    with pytest.raises(AppError) as e:
        reg(slug, "乙", "b@example.invalid")
    assert e.value.code == "FULL"
    cr = client.post(f"/api/v1/public/events/{slug}/cancel", json={"cancel_token": r["cancel_token"]})
    assert cr.status_code == 200 and cr.json()["remaining"] == 1
    assert reg(slug, "乙", "b@example.invalid")[0] == 201
    with pytest.raises(AppError):
        reg(slug, "甲又来", "a@example.invalid")  # full again
    with session_scope() as db:
        assert db.get(Event, eid).seats_taken == 1


def test_outbox_dedupe_and_delivery_and_receipts(client):
    d, h, eid, slug = demo_event(client)
    worker_drain()
    st = client.get(f"/api/v1/events/{eid}/notifications", headers=h).json()["stats"]
    assert st["confirmation"]["delivered"] == 20 and st["confirmation"]["unique_targets"] == 20
    assert st["reminder"]["queued"] == 20 and st["reminder"]["delivered"] == 0
    client.post(f"/api/v1/demo/sessions/{d['demo_id']}/clock", json={"preset": "reminder"}, headers=h)
    worker_drain()
    worker_drain()
    st = client.get(f"/api/v1/events/{eid}/notifications", headers=h).json()["stats"]
    assert st["reminder"]["delivered"] == 20 and st["reminder"]["total"] == 20
    # re-trigger scheduling: nothing new
    client.patch(f"/api/v1/events/{eid}", json={"reminders_enabled": False}, headers=h)
    client.patch(f"/api/v1/events/{eid}", json={"reminders_enabled": True}, headers=h)
    worker_drain()
    msgs = httpx.get("http://127.0.0.1:7245/api/messages", params={"space": d["demo_id"]}).json()["items"]
    assert len([m for m in msgs if "明天" in m["subject"]]) == 20 and sum(m["duplicates"] for m in msgs) == 0


def test_reschedule_supersedes_old_reminders(client):
    d, h, eid, slug = demo_event(client)
    r = client.patch(f"/api/v1/events/{eid}", json={"start_at": "2026-12-27T15:00:00+08:00"}, headers=h).json()
    assert r["needs_republish"] and set(r["pending_changes"]) >= {"start_at", "end_at"}
    assert client.get(f"/api/v1/public/events/{slug}").json()["start_at"].startswith("2026-12-26T14:00")
    p = client.post(f"/api/v1/events/{eid}/publish", headers=h).json()
    assert p["superseded"] == 20 and p["scheduled"] == 20 and p["event"]["schedule_version"] == 2
    items = client.get(f"/api/v1/events/{eid}/notifications", params={"kind": "reminder", "page_size": 100}, headers=h).json()["items"]
    live = [i for i in items if i["status"] == "queued"]
    assert len(live) == 20 and all(i["due_at"].startswith("2026-12-26T14:00") for i in live)
    assert all("15:00" in i["body_preview"] for i in live)
    # superseded ones are never sent even after the clock passes both due times
    client.post(f"/api/v1/demo/sessions/{d['demo_id']}/clock", json={"to": "2026-12-26T14:30:00+08:00"}, headers=h)
    worker_drain()
    worker_drain()
    st = client.get(f"/api/v1/events/{eid}/notifications", headers=h).json()["stats"]["reminder"]
    assert st["superseded"] == 20 and st["delivered"] == 20


def test_temporary_failure_backoff_then_success(client):
    d, h, eid, slug = demo_event(client)
    worker_drain()
    f = client.post(f"/api/v1/demo/sessions/{d['demo_id']}/fault", json={"failures": 2}, headers=h).json()
    client.post(f"/api/v1/demo/sessions/{d['demo_id']}/clock", json={"preset": "reminder"}, headers=h)
    for _ in range(8):
        run_once("pytest")
    with session_scope() as db:
        row = db.get(MessageOutbox, f["outbox_id"])
        assert row.status == "delivered" and row.attempts == 3
        kinds = [r.kind for r in db.scalars(select(Receipt).where(Receipt.outbox_id == row.id).order_by(Receipt.at)).all()]
        assert kinds.count("attempt_failed") == 2 and "accepted" in kinds and "delivered" in kinds


def test_not_yet_due_backlog_never_blocks_a_space_whose_clock_advanced(client, monkeypatch):
    """Regression (judge demo on the dev stack): many demo spaces with frozen clocks still before
    12-25 14:00 each hold 20 queued reminders with the same due_at. A bounded scan ordered by due_at
    used to fill up with those not-yet-due rows, so the space whose clock was advanced never sent."""
    import app.worker as worker
    monkeypatch.setattr(worker, "CLAIM_BATCH", 10)  # smaller than the backlog below, like 500 vs 598 on dev
    backlog = [demo_event(client) for _ in range(2)]  # 40 queued reminders, not due in their spaces
    target, h, eid, _ = demo_event(client)
    worker_drain()  # confirmations of all three spaces delivered; reminders stay queued
    client.post(f"/api/v1/demo/sessions/{target['demo_id']}/clock", json={"preset": "reminder"}, headers=h)
    for _ in range(6):
        run_once("pytest")
    st = client.get(f"/api/v1/events/{eid}/notifications", headers=h).json()["stats"]["reminder"]
    assert st["delivered"] == 20 and st["queued"] == 0 and st["unique_targets"] == 20
    mb = client.get(f"/api/v1/demo/sessions/{target['demo_id']}/mailbox", headers=h).json()["items"]
    assert sum(1 for m in mb if "明天" in m["body"]) == 20
    for d, hb, eb, _ in backlog:  # untouched spaces are still waiting, nothing sent early
        sb = client.get(f"/api/v1/events/{eb}/notifications", headers=hb).json()["stats"]["reminder"]
        assert sb["queued"] == 20 and sb["delivered"] == 0
    # event_end on a backlog space: its due reminders are skipped (never sent after the event)
    d, hb, eb, _ = backlog[0]
    client.post(f"/api/v1/demo/sessions/{d['demo_id']}/clock", json={"preset": "event_end"}, headers=hb)
    for _ in range(4):
        run_once("pytest")
    sb = client.get(f"/api/v1/events/{eb}/notifications", headers=hb).json()["stats"]["reminder"]
    assert sb["skipped"] == 20 and sb["delivered"] == 0 and sb["queued"] == 0


def test_injected_fault_is_bound_to_one_message_not_shared_address(client):
    """Fixture addresses are shared by every isolated demo space. A fault injected in space A
    must not be consumed by space B delivering to the same address (regression of a flaky 24-06)."""
    a, ha, ea, _ = demo_event(client)
    b, hb, eb, _ = demo_event(client)
    worker_drain()
    f = client.post(f"/api/v1/demo/sessions/{a['demo_id']}/fault", json={"failures": 2}, headers=ha).json()
    with session_scope() as db:
        target = db.get(MessageOutbox, f["outbox_id"])
        addr = db.get(Registration, target.registration_id).contact_norm
    # B reaches its reminder time first and delivers to the same address
    client.post(f"/api/v1/demo/sessions/{b['demo_id']}/clock", json={"preset": "reminder"}, headers=hb)
    worker_drain()
    with session_scope() as db:
        b_rows = db.scalars(select(MessageOutbox).join(Registration, Registration.id == MessageOutbox.registration_id)
                            .where(MessageOutbox.event_id == eb, MessageOutbox.kind == "reminder", Registration.contact_norm == addr)).all()
        assert len(b_rows) == 1 and b_rows[0].status == "delivered" and b_rows[0].attempts == 1
    client.post(f"/api/v1/demo/sessions/{a['demo_id']}/clock", json={"preset": "reminder"}, headers=ha)
    for _ in range(8):
        run_once("pytest")
    with session_scope() as db:
        row = db.get(MessageOutbox, f["outbox_id"])
        kinds = [r.kind for r in db.scalars(select(Receipt).where(Receipt.outbox_id == row.id)).all()]
        assert row.status == "delivered" and row.attempts == 3 and kinds.count("attempt_failed") == 2


def test_permanent_failure_goes_to_dead_letter_and_manual_retry(client, monkeypatch):
    d, h, eid, slug = demo_event(client, capacity=3)
    from app import providers
    calls = {"n": 0}

    def boom(*a, **k):
        calls["n"] += 1
        raise providers.PermanentFailure("550 mailbox unavailable (test)")

    monkeypatch.setattr(providers, "send_email", boom)
    reg(slug, "死信", "dead@example.invalid")
    worker_drain(2)
    items = client.get(f"/api/v1/events/{eid}/notifications", params={"status": "dead"}, headers=h).json()["items"]
    assert len(items) == 1 and "550" in items[0]["last_error"]
    monkeypatch.undo()
    r = client.post(f"/api/v1/events/{eid}/notifications/{items[0]['id']}/retry", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "retry"
    worker_drain(3)
    assert client.get(f"/api/v1/events/{eid}/notifications", params={"status": "delivered", "kind": "confirmation"}, headers=h).json()["total"] == 1


def test_sink_down_then_recovers(client, monkeypatch):
    d, h, eid, slug = demo_event(client, capacity=3)
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "smtp_port", 7249)  # nothing listens: connection refused
    reg(slug, "断网", "down@example.invalid")
    run_once("pytest")
    with session_scope() as db:
        row = db.scalar(select(MessageOutbox).where(MessageOutbox.event_id == eid, MessageOutbox.kind == "confirmation"))
        assert row.status == "retry" and "连接失败" in row.last_error
    monkeypatch.undo()
    worker_drain(3)
    with session_scope() as db:
        assert db.get(MessageOutbox, row.id).status == "delivered"


def test_crash_recovery_does_not_resend(client):
    """Simulate a worker that crashed after the provider accepted the message but before recording it."""
    d, h, eid, slug = demo_event(client, capacity=3)
    worker_drain(3)  # flush everything else first so only our message is claimable
    reg(slug, "崩溃", "crash@example.invalid")
    from app.worker import claim_outbox
    items = claim_outbox("crashed-worker")
    assert len(items) == 1
    from app import providers
    providers.send_email(items[0]["to"], items[0]["subject"], items[0]["body"], items[0]["message_id"],
                         {"X-Saig-Space": items[0]["space"], "X-Saig-Outbox": items[0]["id"]})
    with session_scope() as db:  # lease expires (worker died)
        row = db.get(MessageOutbox, items[0]["id"])
        assert row.status == "sending"
        row.locked_until = utcnow() - timedelta(seconds=1)
    worker_drain(3)
    msgs = httpx.get("http://127.0.0.1:7245/api/messages", params={"space": d["demo_id"]}).json()["items"]
    mine = [m for m in msgs if m["message_id"] == items[0]["message_id"]]
    assert len(mine) == 1 and mine[0]["duplicates"] == 0
    with session_scope() as db:
        assert db.get(MessageOutbox, items[0]["id"]).status == "delivered"


def test_cancelled_registration_never_contacted(client):
    d, h, eid, slug = demo_event(client, capacity=3)
    _, r = reg(slug, "取消者", "cancelme@example.invalid")
    client.post(f"/api/v1/public/events/{slug}/cancel", json={"cancel_token": r["cancel_token"]})
    worker_drain(2)
    msgs = httpx.get("http://127.0.0.1:7245/api/messages", params={"space": d["demo_id"]}).json()["items"]
    assert not [m for m in msgs if m["rcpt"] == "cancelme@example.invalid"]


def test_retention_purge_after_clock(client):
    d, h, eid, slug = demo_event(client)
    r = client.post(f"/api/v1/events/{eid}/purge", headers=h)
    assert r.status_code == 409
    client.post(f"/api/v1/demo/sessions/{d['demo_id']}/clock", json={"preset": "retention"}, headers=h)
    run_once("inline")  # maintenance pass purges automatically
    with session_scope() as db:
        regs = db.scalars(select(Registration).where(Registration.event_id == eid)).all()
        assert regs and all(x.contact_norm is None and x.alias == "已删除" for x in regs)
        assert db.get(Event, eid).purged_at is not None
    rep = client.get(f"/api/v1/events/{eid}/report", headers=h).json()["stats"]
    assert rep["registered"] == 20  # statistics survive anonymisation


def test_restart_persistence(client):
    """State lives in the DB: a fresh engine (process restart) sees the same registrations & outbox."""
    d, h, eid, slug = demo_event(client)
    from app import db as dbmod
    dbmod.reset_engine()
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Registration).where(Registration.event_id == eid)) == 20
        assert db.scalar(select(func.count()).select_from(MessageOutbox).where(MessageOutbox.event_id == eid)) == 40


def test_demo_reset_only_touches_own_space(client):
    a, ha, _, _ = demo_event(client)
    b, hb, eb, _ = demo_event(client)
    r = client.post(f"/api/v1/demo/sessions/{a['demo_id']}/reset", json={"confirm": True}, headers=ha)
    assert r.status_code == 200
    assert client.get(f"/api/v1/events/{eb}", headers=hb).status_code == 200
    assert client.post(f"/api/v1/demo/sessions/{b['demo_id']}/reset", json={"confirm": True}, headers=ha).status_code == 403
    with session_scope() as db:
        assert db.get(Space, "org_moyi") is not None
