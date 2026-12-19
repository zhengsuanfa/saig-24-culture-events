"""Recoverable background worker: jobs, notification outbox, provider receipts,
retention purge and demo-space expiry.

    python -m app.worker            # loop
    python -m app.worker --once     # single pass (tests / manual)

State lives only in the database, so a restart resumes exactly where it left
off: expired 'sending' leases are reconciled against provider receipts by
Message-ID before any resend, so a crash never produces a duplicate delivery.
"""
from __future__ import annotations

import argparse
import os
import threading
from concurrent.futures import Future, ThreadPoolExecutor
import shutil
import signal
import socket
import time
from datetime import datetime, timedelta
from typing import Dict, List

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from . import providers
from .clock import space_now
from .config import get_settings
from .db import session_scope, utcnow
from .models import Event, IdempotencyRecord, MessageOutbox, Receipt, Registration, Space, WorkerHeartbeat
from .services import jobs as jobsvc
from .services.events import public_view_fields
from .services.registration import purge_registration

LEASE = timedelta(seconds=60)
CLAIM_BATCH = 200  # rows examined per claim round; every examined row is due, so none can block others
RECEIPT_BATCH = 500
BACKOFF_BASE = float(os.environ.get("BACKOFF_BASE_SECONDS", "2"))
BACKOFF_MAX = float(os.environ.get("BACKOFF_MAX_SECONDS", "300"))
_stop = False
_last_maint = 0.0


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(BACKOFF_MAX, BACKOFF_BASE * (2 ** max(0, attempts - 1))))


def heartbeat(worker_id: str, info: dict) -> None:
    with session_scope() as db:
        hb = db.get(WorkerHeartbeat, worker_id)
        if hb is None:
            hb = WorkerHeartbeat(worker_id=worker_id, beat_at=utcnow(), info=info)
            db.add(hb)
        hb.beat_at, hb.info = utcnow(), info


def _receipt(db: Session, row: MessageOutbox, kind: str, ref: str, detail: str, at: datetime) -> None:
    db.add(Receipt(outbox_id=row.id, kind=kind, provider=row.provider, provider_ref=ref, detail=detail[:300], at=at))


def recover_stale() -> int:
    """Reconcile expired leases: if the provider already has the Message-ID, record it; else retry."""
    now = utcnow()
    with session_scope() as db:
        rows = db.scalars(select(MessageOutbox).where(MessageOutbox.status == "sending", MessageOutbox.locked_until < now)).all()
        if not rows:
            return 0
        found = providers.fetch_receipts([r.message_id for r in rows])
        for r in rows:
            rc = found.get(r.message_id)
            if rc:
                r.status, r.provider_message_id, r.accepted_at = "accepted", rc["provider_ref"], now
                _receipt(db, r, "accepted", rc["provider_ref"], "租约过期后对账：提供商已有该 Message-ID，不重发", now)
            else:
                r.status, r.next_attempt_at, r.last_error = "retry", now, "worker 租约过期（可能重启），重新排队"
            r.locked_by = r.locked_until = None
        return len(rows)


def claim_outbox(worker_id: str, limit: int = 50) -> List[dict]:
    """Claim messages that are due *by their own space's clock* and whose backoff has elapsed.

    Eligibility is decided in SQL. An earlier version scanned the first N queued rows ordered by
    due_at and checked the space clock in Python: with many demo spaces whose frozen clocks were
    still before 12-25 14:00, those not-yet-due rows filled the window and a space whose clock
    had been advanced never got its reminders (head-of-line blocking)."""
    now = utcnow()
    frozen = and_(Space.clock_mode == "frozen", Space.clock_value.isnot(None))
    due_by_space_clock = or_(and_(frozen, MessageOutbox.due_at <= Space.clock_value),
                             and_(~frozen, MessageOutbox.due_at <= now))
    claimed = []
    with session_scope() as db:
        rows = db.execute(
            select(MessageOutbox, Space).join(Space, Space.id == MessageOutbox.space_id)
            .where(MessageOutbox.status.in_(("queued", "retry")),
                   or_(MessageOutbox.next_attempt_at.is_(None), MessageOutbox.next_attempt_at <= now),
                   due_by_space_clock)
            .order_by(MessageOutbox.due_at, MessageOutbox.created_at).limit(CLAIM_BATCH)).all()
        for r, sp in rows:
            reg = db.get(Registration, r.registration_id)
            ev = db.get(Event, r.event_id)
            # only active, consenting registrants of THIS event are ever contacted
            if reg is None or reg.status != "active" or not reg.contact_norm or ev is None or ev.status == "cancelled":
                r.status, r.last_error = "cancelled", "报名已取消/删除或活动已取消，不再发送"
                continue
            if r.kind == "reminder":
                pv = public_view_fields(ev)
                if space_now(sp) >= pv["end_at"]:
                    r.status, r.last_error = "skipped", "活动已结束，行前提醒不再发送"
                    continue
            r.status, r.locked_by, r.locked_until = "sending", worker_id, now + LEASE
            r.attempts += 1
            claimed.append({"id": r.id, "channel": r.channel, "to": reg.contact_norm, "subject": r.subject, "body": r.body,
                            "message_id": r.message_id, "space": r.space_id, "attempts": r.attempts, "max": r.max_attempts})
            if len(claimed) >= limit:
                break
    return claimed


def deliver(item: dict) -> None:
    headers = {"X-Saig-Space": item["space"], "X-Saig-Outbox": item["id"]}
    now = utcnow()
    try:
        if item["channel"] == "email":
            provider, resp = providers.send_email(item["to"], item["subject"], item["body"], item["message_id"], headers)
            ref = resp.split("Queued as")[-1].strip() if "Queued as" in resp else resp[:60]
        else:
            provider, ref = providers.send_sms_sandbox(item["to"], item["body"], item["message_id"], headers)
        outcome, err = "accepted", ""
    except providers.TemporaryFailure as e:
        outcome, err, provider, ref = "temporary", str(e), "", ""
    except providers.PermanentFailure as e:
        outcome, err, provider, ref = "permanent", str(e), "", ""
    except Exception as e:  # noqa: BLE001
        outcome, err, provider, ref = "temporary", f"{type(e).__name__}: {e}", "", ""
    with session_scope() as db:
        r = db.get(MessageOutbox, item["id"])
        if r is None or r.status != "sending":
            return
        r.locked_by = r.locked_until = None
        if outcome == "accepted":
            r.status, r.provider, r.provider_message_id, r.accepted_at, r.last_error = "accepted", provider, ref, now, None
            _receipt(db, r, "accepted", ref, f"{provider} 已接受（SMTP 250 / 沙箱 200）", now)
        elif outcome == "temporary" and r.attempts < r.max_attempts:
            r.status, r.last_error, r.next_attempt_at = "retry", err[:300], now + backoff(r.attempts)
            _receipt(db, r, "attempt_failed", None, f"第 {r.attempts} 次失败：{err}；{backoff(r.attempts).seconds}s 后重试", now)
        else:
            r.status, r.last_error = "dead", err[:300]
            _receipt(db, r, "dead", None, f"进入失败队列（{r.attempts} 次）：{err}", now)


def poll_receipts() -> int:
    """Pull local-sink receipts for every accepted message (in ordered chunks, so old accepted
    messages without a receipt can never hide newer ones)."""
    n = 0
    last_id = ""
    while True:
        with session_scope() as db:
            rows = db.scalars(select(MessageOutbox).where(MessageOutbox.status == "accepted", MessageOutbox.id > last_id)
                              .order_by(MessageOutbox.id).limit(RECEIPT_BATCH)).all()
            if not rows:
                return n
            last_id = rows[-1].id
            found = providers.fetch_receipts([r.message_id for r in rows])
            for r in rows:
                rc = found.get(r.message_id)
                if rc:
                    at = datetime.fromisoformat(rc["delivered_at"])
                    r.status, r.delivered_at = "delivered", at
                    _receipt(db, r, "delivered", rc["provider_ref"], "本地收件器回执：已入信箱（非真实手机/外部邮箱）", utcnow())
                    n += 1
        if len(rows) < RECEIPT_BATCH:
            return n


def maintenance() -> dict:
    """Retention purge (per space clock), idempotency key expiry, demo-space expiry."""
    out = {"purged": 0, "spaces_removed": 0}
    wall = utcnow()
    with session_scope() as db:
        for ev in db.scalars(select(Event).where(Event.purged_at.is_(None))).all():
            sp = db.get(Space, ev.space_id)
            end = public_view_fields(ev)["end_at"] if ev.published_snapshot else ev.end_at
            if space_now(sp) >= end + timedelta(days=ev.retention_days):
                out["purged"] += purge_event(db, ev, space_now(sp))
        db.query(IdempotencyRecord).filter(IdempotencyRecord.created_at < wall - timedelta(days=1)).delete()
        expired = db.scalars(select(Space).where(Space.kind == "demo", Space.expires_at < wall)).all()
        for sp in expired:
            remove_space(db, sp)
            out["spaces_removed"] += 1
    return out


def purge_event(db: Session, ev: Event, now: datetime) -> int:
    n = 0
    for reg in db.scalars(select(Registration).where(Registration.event_id == ev.id, Registration.purged_at.is_(None))).all():
        purge_registration(db, ev, reg, now, "到期清理：活动结束超过保留期", free_seat=False)
        n += 1
    ev.purged_at = now
    return n


def remove_space(db: Session, sp: Space) -> None:
    for ev in db.scalars(select(Event).where(Event.space_id == sp.id)).all():
        shutil.rmtree(get_settings().files_dir / ev.id, ignore_errors=True)
    providers.sink_clear(sp.id)
    db.delete(sp)


class ModelLane:
    """Runs model-gateway jobs on up to SAIG_MAX_CONCURRENCY threads, so a slow model call never holds up
    notification delivery, posters or PDFs in the main loop."""

    def __init__(self, worker_id: str, size: int):
        self.worker_id, self.size = worker_id, max(1, size)
        self.pool = ThreadPoolExecutor(max_workers=self.size, thread_name_prefix="model-job")
        self.running: List[Future] = []
        self.lock = threading.Lock()

    def fill(self) -> int:
        started = 0
        with self.lock:
            self.running = [f for f in self.running if not f.done()]
            while len(self.running) < self.size:
                jid = jobsvc.claim_next(self.worker_id, lane="model")
                if not jid:
                    break
                self.running.append(self.pool.submit(jobsvc.execute, jid))
                started += 1
        return started

    def shutdown(self) -> None:
        self.pool.shutdown(wait=True, cancel_futures=True)


def run_once(worker_id: str = "inline", lane: "ModelLane | None" = None) -> dict:
    global _last_maint
    stats = {"recovered": recover_stale(), "jobs": 0, "sent": 0, "delivered": 0}
    if lane is not None:
        stats["jobs"] += lane.fill()
    for _ in range(3):
        jid = jobsvc.claim_next(worker_id, lane="fast" if lane is not None else None)
        if not jid:
            break
        jobsvc.execute(jid)
        stats["jobs"] += 1
    for item in claim_outbox(worker_id):
        deliver(item)
        stats["sent"] += 1
    stats["delivered"] = poll_receipts()
    if time.time() - _last_maint > get_settings().maintenance_seconds or worker_id == "inline":
        stats.update(maintenance())
        _last_maint = time.time()
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    s = get_settings()
    wid = f"worker-{socket.gethostname()}-{os.getpid()}"

    def _sig(*_):
        global _stop
        _stop = True

    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)
    print(f"[worker] {wid} env={s.env} db={s.database_url} poll={s.worker_poll}s model_threads={s.llm_max_concurrency}", flush=True)
    lane = None if args.once else ModelLane(wid, s.llm_max_concurrency)
    while not _stop:
        try:
            st = run_once(wid, lane)
            heartbeat(wid, {"env": s.env, **{k: v for k, v in st.items() if isinstance(v, int)}})
            if any(st.get(k) for k in ("jobs", "sent", "delivered", "recovered", "purged")):
                print(f"[worker] {st}", flush=True)
        except Exception as e:  # noqa: BLE001 — log and keep the loop alive
            print(f"[worker] error {type(e).__name__}: {e}", flush=True)
        if args.once:
            break
        time.sleep(s.worker_poll)
    if lane is not None:
        lane.shutdown()  # finish in-flight model jobs; a killed worker's jobs are re-queued when their lease expires


if __name__ == "__main__":
    main()
