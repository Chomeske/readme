"""
Уведомления в чат с ботом: новое сообщение, симпатия, матч, комментарий.

Принципы:
- Отправка идёт ФОНОМ (BackgroundTasks) — пользователь не ждёт, пока
  Telegram ответит, это важно на бесплатном тарифе с 0.1 CPU.
- Любая ошибка проглатывается: если бот заблокирован или человек никогда
  не нажимал /start, Telegram ответит 403 — это нормальная ситуация,
  а не повод ронять запрос, в котором отправлялось сообщение.
- В тексте уведомления НЕ пересылается содержимое переписки: только факт
  события. Причина простая — уведомления идут через обычный чат с ботом,
  а переписка задумана как то, что хранится у людей локально.
"""

import logging

import httpx

from app import config

logger = logging.getLogger("notify")

TELEGRAM_API = "https://api.telegram.org"


def _send(telegram_id: str, text: str) -> None:
    if not config.BOT_TOKEN:
        return
    try:
        httpx.post(
            f"{TELEGRAM_API}/bot{config.BOT_TOKEN}/sendMessage",
            json={"chat_id": telegram_id, "text": text, "disable_notification": False},
            timeout=5.0,
        )
    except Exception:
        # Сознательно молча: недоставленное уведомление не должно ломать основное действие.
        logger.info("Не удалось отправить уведомление пользователю %s", telegram_id, exc_info=False)


def notify_new_message(telegram_id: str, *, is_comment: bool = False) -> None:
    text = (
        "Кто-то прокомментировал абзац твоей анкеты. Загляни в приложение."
        if is_comment
        else "Тебе написали. Загляни в приложение."
    )
    _send(telegram_id, text)


def notify_new_like(telegram_id: str) -> None:
    _send(telegram_id, "Кому-то понравилась твоя анкета — и он(а) дочитал(а) её до конца.")


def notify_match(telegram_id: str) -> None:
    _send(telegram_id, "Взаимно! Теперь можно написать друг другу в приложении.")
