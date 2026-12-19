"""Idempotent seed for the organisation space: the 墨以文化 organiser account and
the sample event (plan + poster, published, ZERO registrations — synthetic
registrations only ever live in isolated demo spaces).

    python -m app.seed
"""
from __future__ import annotations

import json
import sys

from sqlalchemy import select

from .config import FIXTURES, get_settings
from .db import session_scope, utcnow
from .models import Event, Space, User
from .security import hash_password
from .services import demo as demosvc

ORG_ID = "org_moyi"


def main() -> int:
    s = get_settings()
    if not s.organizer_password:
        print("ORGANIZER_PASSWORD 未设置（.env）——跳过组织者账号创建", file=sys.stderr)
        return 1
    with session_scope() as db:
        sp = db.get(Space, ORG_ID)
        if sp is None:
            sp = Space(id=ORG_ID, kind="org", name=s.org_name, clock_mode="system", created_at=utcnow())
            db.add(sp)
            db.flush()
        u = db.scalar(select(User).where(User.username == s.organizer_username))
        if u is None:
            db.add(User(space_id=ORG_ID, username=s.organizer_username, name="林青", role="owner", password_hash=hash_password(s.organizer_password)))
        else:
            u.password_hash = hash_password(s.organizer_password)
        has_event = db.scalar(select(Event.id).where(Event.space_id == ORG_ID))
    if not has_event:
        with session_scope() as db:
            sp = db.get(Space, ORG_ID)
            ev = demosvc.build_event(db, sp, json.loads((FIXTURES / "event.json").read_text(encoding="utf-8")), publish=True, slug_hint="lihuangpi")
            db.flush()
            demosvc.render_now(db, ev)
            print(f"seeded event {ev.id} slug={ev.slug}")
    print(f"organiser account ready: {s.organizer_username} (space {ORG_ID})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
