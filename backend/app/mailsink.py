"""Local SMTP receiver + SMS sandbox + inbox web page (本地收件器).

Runs a real SMTP server (aiosmtpd) on 127.0.0.1:SINK_SMTP_PORT and an HTTP API
on SINK_HTTP_PORT. It never relays anything: messages are stored in
DATA_DIR/mailbox.sqlite. It is clearly NOT an external provider; receipts it
returns are local-sink receipts. Fault injection (temporary 451 for a given
recipient) exists so retries/backoff can be demonstrated.

    python -m app.mailsink        (ports from env: SINK_SMTP_PORT, SINK_HTTP_PORT)
"""
from __future__ import annotations

import html
import json
import os
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from email import message_from_bytes
from email.header import decode_header, make_header
from email.policy import default as default_policy

import uvicorn
from aiosmtpd.controller import Controller
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from .config import get_settings
from .security import mask_text

_lock = threading.Lock()
FAULTS: dict = {}  # "mid:<Message-ID>" or "rcpt:<address>" -> remaining temporary failures


def db_path() -> str:
    return str(get_settings().data_dir / "mailbox.sqlite")


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(db_path(), timeout=30, check_same_thread=False)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("""CREATE TABLE IF NOT EXISTS messages(
        id TEXT PRIMARY KEY, message_id TEXT UNIQUE, channel TEXT, provider_ref TEXT, mail_from TEXT, rcpt TEXT,
        subject TEXT, body TEXT, space TEXT, outbox_id TEXT, received_at TEXT, duplicates INTEGER DEFAULT 0)""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_space ON messages(space)")
    return c


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def store(channel: str, message_id: str, rcpt: str, subject: str, body: str, space: str, outbox_id: str, mail_from: str = "") -> str:
    with _lock:
        c = conn()
        try:
            row = c.execute("SELECT provider_ref FROM messages WHERE message_id=?", (message_id,)).fetchone()
            if row:  # provider-level idempotency: same Message-ID is stored once
                c.execute("UPDATE messages SET duplicates=duplicates+1 WHERE message_id=?", (message_id,))
                c.commit()
                return row[0]
            ref = ("sink-" if channel == "email" else "sms-") + uuid.uuid4().hex[:12]
            c.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?,0)",
                      (uuid.uuid4().hex, message_id, channel, ref, mail_from, rcpt, subject, body, space, outbox_id, now_iso()))
            c.commit()
            return ref
        finally:
            c.close()


def take_fault(key: str) -> bool:
    key = key.strip().lower()
    with _lock:
        n = FAULTS.get(key, 0)
        if n > 0:
            FAULTS[key] = n - 1
            return True
    return False


class Handler:
    async def handle_RCPT(self, server, session, envelope, address, rcpt_options):
        if take_fault("rcpt:" + address):
            return "451 4.3.0 Temporary local failure (injected for retry demo)"
        envelope.rcpt_tos.append(address)
        return "250 OK"

    async def handle_DATA(self, server, session, envelope):
        msg = message_from_bytes(envelope.content, policy=default_policy)
        subject = str(make_header(decode_header(msg.get("Subject", ""))))
        body = msg.get_body(preferencelist=("plain",))
        text = body.get_content() if body else ""
        mid = msg.get("Message-ID", f"<{uuid.uuid4().hex}@sink>")
        # A fault bound to one Message-ID only hits that message: fixture addresses are shared
        # between isolated demo spaces, so keying by recipient alone could be consumed by another space.
        if take_fault("mid:" + str(mid)):
            return "451 4.3.0 Temporary local failure (injected for retry demo)"
        refs = [store("email", mid, r, subject, text, msg.get("X-Saig-Space", ""), msg.get("X-Saig-Outbox", ""), envelope.mail_from)
                for r in envelope.rcpt_tos]
        return f"250 2.0.0 Queued as {refs[0]}"


api = FastAPI(title="SAIG #24 local mail sink", docs_url=None, redoc_url=None)


@api.get("/api/health")
def health():
    return {"status": "ok", "kind": "local-smtp-sink", "external": False}


@api.get("/api/messages")
def messages(space: str = "", limit: int = 500):
    c = conn()
    try:
        q = "SELECT id,message_id,channel,provider_ref,rcpt,subject,body,space,outbox_id,received_at,duplicates FROM messages"
        args: tuple = ()
        if space:
            q += " WHERE space=?"
            args = (space,)
        q += " ORDER BY received_at DESC LIMIT ?"
        rows = c.execute(q, args + (limit,)).fetchall()
    finally:
        c.close()
    keys = ["id", "message_id", "channel", "provider_ref", "rcpt", "subject", "body", "space", "outbox_id", "received_at", "duplicates"]
    return {"items": [dict(zip(keys, r)) for r in rows]}


@api.delete("/api/messages")
def clear(space: str):
    with _lock:
        c = conn()
        c.execute("DELETE FROM messages WHERE space=?", (space,))
        c.commit()
        c.close()
    return {"cleared": True}


@api.post("/api/receipts")
async def receipts(req: Request):
    ids = (await req.json()).get("message_ids", [])[:500]
    if not ids:
        return {"items": []}
    c = conn()
    try:
        marks = ",".join("?" * len(ids))
        rows = c.execute(f"SELECT message_id, provider_ref, received_at FROM messages WHERE message_id IN ({marks})", ids).fetchall()
    finally:
        c.close()
    return {"items": [{"message_id": m, "provider_ref": p, "delivered_at": t, "kind": "local-sink-receipt"} for m, p, t in rows]}


@api.post("/api/sms")
async def sms(req: Request):
    b = await req.json()
    to = str(b.get("to", ""))
    if not to:
        return JSONResponse({"error": "to required"}, status_code=400)
    if take_fault("mid:" + str(b.get("message_id", ""))) or take_fault("rcpt:" + to):
        return JSONResponse({"error": "temporary sandbox failure (injected)"}, status_code=503)
    h = b.get("headers") or {}
    ref = store("sms", b.get("message_id", ""), to, "短信", b.get("body", ""), h.get("X-Saig-Space", ""), h.get("X-Saig-Outbox", ""))
    return {"provider_message_id": ref, "sandbox": True}


@api.post("/api/faults")
async def faults(req: Request):
    b = await req.json()
    key = ("mid:" + str(b["message_id"])) if b.get("message_id") else ("rcpt:" + str(b["recipient"]))
    with _lock:
        FAULTS[key.strip().lower()] = int(b.get("failures", 1))
    return {"ok": True, "faults": len(FAULTS), "scope": key.split(":", 1)[0]}


@api.get("/", response_class=HTMLResponse)
def inbox(space: str = ""):
    items = messages(space)["items"]
    rows = "".join(
        f"<tr><td>{html.escape(m['received_at'][:19].replace('T', ' '))}</td><td>{html.escape(m['channel'])}</td>"
        f"<td>{html.escape(mask_text(m['rcpt']))}</td><td>{html.escape(m['subject'])}</td><td class=b>{html.escape(m['body'])}</td>"
        f"<td><code>{html.escape(m['message_id'])}</code><br><small>{html.escape(m['space'])}</small></td></tr>" for m in items)
    return f"""<!doctype html><meta charset=utf-8><title>本地收件器 · SAIG #24</title>
<style>body{{font:14px system-ui,'PingFang SC';margin:24px;color:#143c36;background:#faf5ee}}table{{border-collapse:collapse;width:100%;background:#fff}}
td,th{{border:1px solid #e3d6c2;padding:6px 8px;vertical-align:top;text-align:left}}.b{{max-width:520px}}.note{{background:#fff3e6;padding:10px 14px;border-radius:8px}}</style>
<h1>本地收件器（{html.escape(get_settings().env)}）</h1>
<p class=note>这是项目内运行的本地 SMTP 收件器与短信沙箱，<b>不是外部邮件/短信提供商</b>，不会向任何真实邮箱或手机转发。共 {len(items)} 条{('（空间 ' + html.escape(space) + '）') if space else ''}。</p>
<table><tr><th>收到时间(UTC)</th><th>通道</th><th>收件人（脱敏）</th><th>主题</th><th>正文</th><th>Message-ID / 空间</th></tr>{rows}</table>"""


def main() -> None:
    smtp_port = int(os.environ.get("SINK_SMTP_PORT", "7240"))
    http_port = int(os.environ.get("SINK_HTTP_PORT", "7241"))
    conn().close()
    ctl = Controller(Handler(), hostname="127.0.0.1", port=smtp_port, server_hostname="saig24-sink.local")
    ctl.start()
    print(json.dumps({"sink": "started", "smtp": smtp_port, "http": http_port, "db": db_path()}), flush=True)
    try:
        uvicorn.run(api, host="127.0.0.1", port=http_port, log_level="warning")
    finally:
        ctl.stop()
        time.sleep(0.1)


if __name__ == "__main__":
    main()
