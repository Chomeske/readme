"""
Простейший rate-limit «N действий за окно» на пользователя.

Зачем: без него один аккаунт может за минуту оставить тысячу жалоб на
конкурента, залайкать всю базу или заспамить блог. Это не защита от DDoS
(её должен давать хостинг/CDN), а защита от злоупотреблений внутри логики.

Хранилище — общий с игровыми сессиями Redis; без него — память процесса.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, status

from app import session_store

_lock = threading.Lock()
_memory: dict[str, deque[float]] = defaultdict(deque)


def _memory_hit(key: str, limit: int, window: int) -> bool:
    now = time.time()
    with _lock:
        q = _memory[key]
        while q and q[0] <= now - window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def _redis_hit(key: str, limit: int, window: int) -> bool:
    r = session_store.redis_client()
    assert r is not None
    pipe = r.pipeline()
    pipe.incr(key)
    pipe.expire(key, window, nx=True)
    count, _ = pipe.execute()
    return int(count) <= limit


def check(action: str, subject: str, *, limit: int, window_seconds: int) -> None:
    """Бросает 429, если subject уже сделал action >= limit раз за window."""
    key = f"rl:{action}:{subject}"
    ok = _redis_hit(key, limit, window_seconds) if session_store.redis_client() else _memory_hit(key, limit, window_seconds)
    if not ok:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Слишком много действий, попробуй позже",
            headers={"Retry-After": str(window_seconds)},
        )


def reset_for_tests() -> None:
    with _lock:
        _memory.clear()
