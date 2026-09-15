"""
Аутентификация через Telegram Mini App initData.

Как это работает
----------------
Когда Telegram открывает мини-апп, он передаёт фронту строку `initData`
(query-string: user=..., auth_date=..., hash=...). Поле `hash` — это
HMAC-SHA256 от остальных полей, посчитанный ключом, производным от токена
бота. Токен бота знаем только мы и Telegram, поэтому:

  * подделать `user.id` нельзя — hash не сойдётся;
  * повторно использовать старый initData нельзя — проверяем `auth_date`.

Фронт должен отправлять initData в КАЖДОМ запросе в заголовке:

    Authorization: tma <initData>

(или, эквивалентно, `X-Telegram-Init-Data: <initData>`).

Ни один эндпоинт больше не принимает telegram_id из тела запроса —
личность берётся ТОЛЬКО из проверенной подписи.

Официальное описание алгоритма:
https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app import config, models
from app.crud_helpers import get_or_create_user
from app.database import get_db


@dataclass(frozen=True)
class TelegramIdentity:
    telegram_id: str
    username: str | None
    first_name: str | None


class InitDataError(ValueError):
    """Любая причина, по которой initData нельзя принять."""


def _compute_hash(data_check_string: str, bot_token: str) -> str:
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    return hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()


def validate_init_data(init_data: str, bot_token: str, *, max_age_seconds: int, now: float | None = None) -> TelegramIdentity:
    """
    Проверяет подпись и свежесть initData. Бросает InitDataError при любой проблеме.
    Никаких «мягких» режимов: либо подпись верна, либо запрос отвергается.
    """
    if not init_data or len(init_data) > 8192:
        raise InitDataError("initData пустой или подозрительно большой")

    try:
        pairs = parse_qsl(init_data, strict_parsing=True, keep_blank_values=True)
    except ValueError as e:
        raise InitDataError(f"initData не является корректной query-строкой: {e}") from e

    data = dict(pairs)
    if len(data) != len(pairs):
        raise InitDataError("initData содержит дублирующиеся ключи")

    received_hash = data.pop("hash", None)
    if not received_hash:
        raise InitDataError("в initData нет поля hash")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    expected_hash = _compute_hash(data_check_string, bot_token)

    # compare_digest — защита от timing-атак на посимвольное сравнение
    if not hmac.compare_digest(expected_hash, received_hash):
        raise InitDataError("подпись initData не сходится")

    try:
        auth_date = int(data.get("auth_date", ""))
    except ValueError as e:
        raise InitDataError("auth_date отсутствует или не число") from e

    current = now if now is not None else time.time()
    if auth_date > current + 60:
        raise InitDataError("auth_date из будущего")
    if current - auth_date > max_age_seconds:
        raise InitDataError("initData устарел — переоткрой мини-апп")

    try:
        user = json.loads(data.get("user", ""))
    except (ValueError, TypeError) as e:
        raise InitDataError("поле user отсутствует или не JSON") from e
    if not isinstance(user, dict) or "id" not in user:
        raise InitDataError("в поле user нет id")

    telegram_id = str(user["id"])
    if not telegram_id.isdigit():
        raise InitDataError("user.id не число")

    username = user.get("username")
    first_name = user.get("first_name")
    return TelegramIdentity(
        telegram_id=telegram_id,
        username=str(username) if username else None,
        first_name=str(first_name) if first_name else None,
    )


def _extract_init_data(authorization: str | None, x_init_data: str | None) -> str | None:
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "tma" and value:
            return value.strip()
    if x_init_data:
        return x_init_data.strip()
    return None


def get_identity(
    authorization: str | None = Header(default=None),
    x_telegram_init_data: str | None = Header(default=None),
    x_dev_telegram_id: str | None = Header(default=None),
) -> TelegramIdentity:
    """
    FastAPI-зависимость: кто делает запрос. 401, если подписи нет или она неверна.
    """
    # Аварийный локальный режим — см. config.DEV_AUTH_BYPASS. В проде мёртв.
    if config.DEV_AUTH_BYPASS and x_dev_telegram_id:
        if not x_dev_telegram_id.isdigit() or len(x_dev_telegram_id) > 20:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "X-Dev-Telegram-Id должен быть числом")
        return TelegramIdentity(telegram_id=x_dev_telegram_id, username=None, first_name=None)

    init_data = _extract_init_data(authorization, x_telegram_init_data)
    if not init_data:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Нужен заголовок 'Authorization: tma <initData>'",
            headers={"WWW-Authenticate": "tma"},
        )

    if not config.BOT_TOKEN:
        # Не 401 — это не вина клиента, это сервер неправильно настроен.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Сервер не настроен: нет BOT_TOKEN")

    try:
        return validate_init_data(init_data, config.BOT_TOKEN, max_age_seconds=config.INIT_DATA_MAX_AGE_SECONDS)
    except InitDataError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Недействительный initData: {e}") from e


def get_current_user(
    identity: TelegramIdentity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> models.User:
    """Проверенный пользователь как запись в БД (создаётся при первом визите)."""
    user = get_or_create_user(db, identity.telegram_id)
    # Держим актуальный @username — он нужен для обмена контактами после матча.
    # Если в initData username нет (Telegram его не всегда присылает / у юзера
    # его нет) — сохранённое значение не стираем.
    if identity.username and identity.username != user.username:
        user.username = identity.username
        db.commit()
    if user.is_banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Аккаунт заблокирован")
    return user


def get_current_admin(user: models.User = Depends(get_current_user)) -> models.User:
    """Только для модераторских эндпоинтов. Список — ADMIN_TELEGRAM_IDS в окружении."""
    if user.telegram_id not in config.ADMIN_TELEGRAM_IDS:
        # 404, а не 403: не подтверждаем существование админских ручек посторонним
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return user
