"""Auth dependencies. Organiser endpoints need `Authorization: Bearer <token>`;
each token is bound to exactly one Space, and every resource lookup is
filtered by that space (cross-space access → 404, never data)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from .db import get_db, utcnow
from .errors import Unauthorized
from .models import ApiToken, Space, User
from .security import new_token, sha256_hex


@dataclass
class Principal:
    user: User
    space: Space
    token_hash: str

    @property
    def actor(self) -> str:
        return f"{self.user.username}({self.user.role})"


def issue_token(db: Session, user: User, hours: int = 12) -> str:
    tok = new_token()
    db.add(ApiToken(token_hash=sha256_hex(tok), user_id=user.id, created_at=utcnow(), expires_at=utcnow() + timedelta(hours=hours)))
    return tok


def principal(request: Request, authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Unauthorized("需要组织者登录（Authorization: Bearer <token>）")
    th = sha256_hex(authorization.split(" ", 1)[1].strip())
    tok = db.get(ApiToken, th)
    if tok is None or tok.expires_at < utcnow():
        raise Unauthorized("登录已失效，请重新登录")
    user = db.get(User, tok.user_id)
    space = db.get(Space, user.space_id) if user else None
    if user is None or space is None:
        raise Unauthorized("账号不存在")
    request.state.actor = f"{user.username}"
    return Principal(user=user, space=space, token_hash=th)
