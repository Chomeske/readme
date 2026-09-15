"""
Хранилище состояния игровых сессий (и счётчиков rate-limit).

Redis (Upstash) в проде, in-memory fallback для тестов и локальной
разработки. Если REDIS_URL не задан в проде — предупреждение в лог
(см. config.validate_startup): при рестарте инстанса все сессии пропадут.
"""

import json
import logging
import threading
import time
from typing import Any

from app import config

logger = logging.getLogger("session_store")

SESSION_TTL_SECONDS = 60 * 60 * 6  # сессия игры считается брошенной через 6 часов простоя

_redis_client = None
if config.REDIS_URL:
    import redis as redis_lib

    _redis_client = redis_lib.from_url(config.REDIS_URL, decode_responses=True, socket_timeout=3)

# Fallback-хранилище: значение + время истечения, чтобы TTL работал и без Redis
_lock = threading.Lock()
_memory_store: dict[str, tuple[str, float]] = {}


def redis_client():
    return _redis_client


def _key(session_id: str) -> str:
    return f"game_session:{session_id}"


def _memory_get(key: str) -> str | None:
    with _lock:
        item = _memory_store.get(key)
        if item is None:
            return None
        raw, expires_at = item
        if expires_at < time.time():
            _memory_store.pop(key, None)
            return None
        return raw


def get_session(session_id: str) -> dict[str, Any] | None:
    key = _key(session_id)
    raw = _redis_client.get(key) if _redis_client else _memory_get(key)
    if raw is None:
        return None
    return json.loads(raw)


def set_session(session_id: str, data: dict[str, Any]) -> None:
    raw = json.dumps(data, ensure_ascii=False)
    key = _key(session_id)
    if _redis_client:
        _redis_client.set(key, raw, ex=SESSION_TTL_SECONDS)
    else:
        with _lock:
            _memory_store[key] = (raw, time.time() + SESSION_TTL_SECONDS)


def delete_session(session_id: str) -> None:
    key = _key(session_id)
    if _redis_client:
        _redis_client.delete(key)
    else:
        with _lock:
            _memory_store.pop(key, None)
