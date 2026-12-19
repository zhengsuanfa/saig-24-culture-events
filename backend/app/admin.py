"""Maintenance commands.  python -m app.admin reset-demos"""
from __future__ import annotations

import sys

from sqlalchemy import select

from .db import session_scope
from .models import Space
from .worker import remove_space


def reset_demos() -> int:
    with session_scope() as db:
        spaces = db.scalars(select(Space).where(Space.kind == "demo")).all()
        for sp in spaces:
            remove_space(db, sp)
        print(f"removed {len(spaces)} demo/sandbox spaces (organisation space untouched)")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit(reset_demos() if cmd == "reset-demos" else (print("usage: python -m app.admin reset-demos") or 2))
