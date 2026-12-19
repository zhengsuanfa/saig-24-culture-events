"""Token hashing, password hashing (PBKDF2), contact normalisation & masking."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from typing import Tuple

from .errors import ValidationFailed

PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def new_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_password(pw: str, salt: str = "") -> str:
    salt = salt or secrets.token_hex(8)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 120_000)
    return f"pbkdf2${salt}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, salt, _ = stored.split("$", 2)
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(pw, salt), stored)


def normalize_contact(raw: str) -> Tuple[str, str]:
    """Returns (type, normalised). Raises ValidationFailed with a field error."""
    s = (raw or "").strip()
    if not s:
        raise ValidationFailed("请填写手机号或邮箱", details={"contact": "required"})
    if "@" in s:
        s = s.lower()
        if len(s) > 254 or not EMAIL_RE.match(s):
            raise ValidationFailed("邮箱格式不正确", details={"contact": "invalid_email"})
        return "email", s
    digits = re.sub(r"[\s\-()]", "", s)
    if digits.startswith("+86"):
        digits = digits[3:]
    elif digits.startswith("0086"):
        digits = digits[4:]
    if not PHONE_RE.match(digits):
        raise ValidationFailed("手机号格式不正确（中国大陆 11 位手机号）", details={"contact": "invalid_phone"})
    return "phone", digits


def mask_contact(kind: str, norm: str) -> str:
    if kind == "phone":
        return norm[:3] + "****" + norm[-4:]
    local, _, domain = norm.partition("@")
    head = local[:1] if len(local) <= 3 else local[:2]
    return f"{head}***@{domain}"


def mask_text(text: str) -> str:
    """Log/response scrubber: hides phone numbers and email local parts."""
    text = re.sub(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)", r"\1****\2", text)
    text = re.sub(r"([A-Za-z0-9._%+\-]{1,2})[A-Za-z0-9._%+\-]*@", r"\1***@", text)
    return text


def is_local_only_domain(email: str) -> bool:
    """Reserved/test TLDs that must never leave the machine (RFC 2606/6761)."""
    domain = email.rsplit("@", 1)[-1].lower()
    return domain.endswith((".invalid", ".test", ".example", ".localhost", ".local")) or domain in (
        "example.com", "example.org", "example.net", "localhost") or domain.endswith(
        (".example.com", ".example.org", ".example.net"))
