"""Notification providers.

* Email → SMTP. In this build SMTP_MODE=local-sink: the only reachable server
  is the project's own local SMTP receiver (scripts start it on 7240/7242).
  Reserved test domains (.invalid, example.*, .test …) are ALWAYS routed to the
  local sink, even if an external SMTP relay were configured later, and an
  external relay is refused unless SMTP_ALLOW_EXTERNAL=1 is set explicitly.
* SMS → sandbox endpoint of the same local service (no SMS authorisation).
Statuses: SMTP 250 = 提供商接受 (accepted); a receipt fetched back from the
receiver = 已送达 (delivered, local-sink receipt, NOT a real phone/inbox).
"""
from __future__ import annotations

import smtplib
import socket
from email.message import EmailMessage
from email.utils import formatdate
from typing import Dict, List, Optional, Tuple

import httpx

from .config import get_settings
from .security import is_local_only_domain

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


class TemporaryFailure(Exception):
    pass


class PermanentFailure(Exception):
    pass


def smtp_target(recipient: str) -> Tuple[str, int, str]:
    s = get_settings()
    if s.smtp_mode != "external" or is_local_only_domain(recipient):
        host, port, provider = s.smtp_host, s.smtp_port, "local-smtp-sink"
        if host not in LOCAL_HOSTS:
            raise PermanentFailure("local-sink 模式下 SMTP_HOST 必须是本机地址，拒绝外发")
        return host, port, provider
    if not s.smtp_allow_external:
        raise PermanentFailure("外部 SMTP 未授权（SMTP_ALLOW_EXTERNAL!=1），拒绝外发")
    return s.smtp_host, s.smtp_port, "smtp"


def send_email(recipient: str, subject: str, body: str, message_id: str, headers: Dict[str, str]) -> Tuple[str, str]:
    host, port, provider = smtp_target(recipient)
    msg = EmailMessage()
    msg["From"] = "墨以文化活动通知 <notice@saig24.local>"
    msg["To"] = recipient
    msg["Subject"] = subject
    msg["Message-ID"] = message_id
    msg["Date"] = formatdate(localtime=True)
    for k, v in headers.items():
        msg[k] = v
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            smtp.ehlo()
            code, resp = smtp.mail("notice@saig24.local")
            if code >= 400:
                raise (TemporaryFailure if code < 500 else PermanentFailure)(f"MAIL {code} {resp.decode(errors='ignore')}")
            code, resp = smtp.rcpt(recipient)
            if code >= 400:
                raise (TemporaryFailure if code < 500 else PermanentFailure)(f"RCPT {code} {resp.decode(errors='ignore')}")
            code, resp = smtp.data(msg.as_bytes())
            if code >= 400:
                raise (TemporaryFailure if code < 500 else PermanentFailure)(f"DATA {code} {resp.decode(errors='ignore')}")
            return provider, resp.decode(errors="ignore")
    except (ConnectionError, socket.timeout, smtplib.SMTPServerDisconnected, OSError) as e:
        if isinstance(e, (TemporaryFailure, PermanentFailure)):
            raise
        raise TemporaryFailure(f"SMTP 连接失败：{type(e).__name__}")


def send_sms_sandbox(recipient: str, body: str, message_id: str, headers: Dict[str, str]) -> Tuple[str, str]:
    s = get_settings()
    try:
        r = httpx.post(f"{s.mailbox_api}/api/sms", json={"to": recipient, "body": body, "message_id": message_id, "headers": headers}, timeout=10)
    except httpx.HTTPError as e:
        raise TemporaryFailure(f"短信沙箱连接失败：{type(e).__name__}")
    if r.status_code >= 500 or r.status_code == 429:
        raise TemporaryFailure(f"短信沙箱 HTTP {r.status_code}")
    if r.status_code >= 400:
        raise PermanentFailure(f"短信沙箱拒绝 HTTP {r.status_code}")
    return "sms-sandbox", r.json().get("provider_message_id", "")


def fetch_receipts(message_ids: List[str]) -> Dict[str, dict]:
    if not message_ids:
        return {}
    s = get_settings()
    try:
        r = httpx.post(f"{s.mailbox_api}/api/receipts", json={"message_ids": message_ids}, timeout=10)
        r.raise_for_status()
        return {x["message_id"]: x for x in r.json()["items"]}
    except httpx.HTTPError:
        return {}


def sink_health() -> Tuple[bool, str]:
    s = get_settings()
    try:
        r = httpx.get(f"{s.mailbox_api}/api/health", timeout=2)
        ok = r.status_code == 200
        return ok, (f"本地收件器在线（SMTP {s.smtp_host}:{s.smtp_port}，非外部提供商）" if ok else f"HTTP {r.status_code}")
    except httpx.HTTPError as e:
        return False, f"本地收件器不可达：{type(e).__name__}"


def sink_messages(space_id: str) -> List[dict]:
    s = get_settings()
    r = httpx.get(f"{s.mailbox_api}/api/messages", params={"space": space_id}, timeout=5)
    r.raise_for_status()
    return r.json()["items"]


def sink_fault(recipient: str, failures: int, message_id: str = "") -> None:
    """Ask the local sink to reject the next `failures` deliveries temporarily (451 / HTTP 503).
    With message_id the fault applies to that one message only."""
    s = get_settings()
    httpx.post(f"{s.mailbox_api}/api/faults", json={"recipient": recipient, "message_id": message_id, "failures": failures},
               timeout=5).raise_for_status()


def sink_clear(space_id: str) -> None:
    s = get_settings()
    try:
        httpx.delete(f"{s.mailbox_api}/api/messages", params={"space": space_id}, timeout=5)
    except httpx.HTTPError:
        pass
