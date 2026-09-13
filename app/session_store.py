"""
Хранилище состояния игровых сессий.

Раньше сессии жили в питоновском словаре в памяти процесса games.py —
это ломалось при перезапуске сервера и не работало бы при нескольких
инстансах API. Теперь состояние живёт в Redis (Upstash в проде),
с fallback на in-memory словарь, если REDIS_URL не задан — это нужно
для тестов и локальной разработки без поднятого Redis.
"""

import json
import os
from typing import Any

_REDIS_URL = os.getenv("REDIS_URL")
_SESSION_TTL_SECONDS = 60 * 60 * 6  # сессия игры считается брошенной через 6 часов простоя

_redis_client = None
if _REDIS_URL:
    import redis as redis_lib
    _redis_client = redis_lib.from_url(_REDIS_URL, decode_responses=True)

# Fallback-хранилище для тестов/локальной разработки без Redis
_memory_store: dict[str, str] = {}


def _key(session_id: str) -> str:
    return f"game_session:{session_id}"


def get_session(session_id: str) -> dict[str, Any] | None:
    raw = _redis_client.get(_key(session_id)) if _redis_client else _memory_store.get(_key(session_id))
    if raw is None:
        return None
    return json.loads(raw)


def set_session(session_id: str, data: dict[str, Any]) -> None:
    raw = json.dumps(data)
    if _redis_client:
        _redis_client.set(_key(session_id), raw, ex=_SESSION_TTL_SECONDS)
    else:
        _memory_store[_key(session_id)] = raw


def delete_session(session_id: str) -> None:
    if _redis_client:
        _redis_client.delete(_key(session_id))
    else:
        _memory_store.pop(_key(session_id), None)
