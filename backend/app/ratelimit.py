"""Small in-memory sliding-window limiter (per process)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from .errors import RateLimited

_lock = threading.Lock()
_hits = defaultdict(deque)


def check(key: str, limit: int, window: float) -> None:
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise RateLimited(f"请求过于频繁，请 {int(window - (now - q[0])) + 1} 秒后重试")
        q.append(now)


def reset() -> None:
    with _lock:
        _hits.clear()
