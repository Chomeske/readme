"""
Единая точка чтения переменных окружения.

Всё, что влияет на безопасность, читается здесь и ТОЛЬКО здесь, чтобы
было видно в одном месте, какие ручки у сервиса есть и что они делают.
"""

import logging
import os

logger = logging.getLogger("config")

ENV = os.getenv("ENV", "development").lower()            # development | production
IS_PRODUCTION = ENV == "production"

# Токен бота — им Telegram подписывает initData. Без него мы не можем
# отличить настоящего пользователя от подделки. В проде ОБЯЗАТЕЛЕН.
BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# Аварийный режим для локальной разработки без бота: принимает заголовок
# X-Dev-Telegram-Id как есть. Включается ТОЛЬКО если явно выставить
# DEV_AUTH_BYPASS=1 и при этом ENV != production. В проде игнорируется всегда.
DEV_AUTH_BYPASS = os.getenv("DEV_AUTH_BYPASS", "") == "1" and not IS_PRODUCTION

# Сколько секунд initData считается свежим. Telegram рекомендует проверять
# auth_date — иначе один раз перехваченный initData работал бы вечно.
INIT_DATA_MAX_AGE_SECONDS = int(os.getenv("INIT_DATA_MAX_AGE_SECONDS", str(60 * 60 * 24)))

# Telegram ID модераторов через запятую: "12345,67890"
ADMIN_TELEGRAM_IDS: frozenset[str] = frozenset(
    x.strip() for x in os.getenv("ADMIN_TELEGRAM_IDS", "").split(",") if x.strip()
)

# Домены фронта через запятую. "*" оставлять только на разработке.
ALLOWED_ORIGINS: list[str] = [
    x.strip() for x in os.getenv("ALLOWED_ORIGINS", "*").split(",") if x.strip()
]

# Скрыть /docs и /openapi.json в проде (не уязвимость, но лишняя карта для атакующего)
DISABLE_DOCS = os.getenv("DISABLE_DOCS", "1" if IS_PRODUCTION else "0") == "1"

REDIS_URL = os.getenv("REDIS_URL")


def validate_startup() -> None:
    """Громко ругаемся в лог на небезопасные конфигурации. В проде — падаем."""
    problems: list[str] = []

    if not BOT_TOKEN and not DEV_AUTH_BYPASS:
        problems.append(
            "BOT_TOKEN не задан и DEV_AUTH_BYPASS выключен — ни один авторизованный "
            "запрос не пройдёт (все получат 503). Задай BOT_TOKEN."
        )
    if DEV_AUTH_BYPASS:
        logger.warning("!!! DEV_AUTH_BYPASS включён — любой может назваться кем угодно. Только локально !!!")
    if IS_PRODUCTION and "*" in ALLOWED_ORIGINS:
        logger.warning("ALLOWED_ORIGINS='*' в проде — сузь до домена фронта.")
    if IS_PRODUCTION and not ADMIN_TELEGRAM_IDS:
        logger.warning("ADMIN_TELEGRAM_IDS пуст — модераторские эндпоинты недоступны никому.")
    if IS_PRODUCTION and not REDIS_URL:
        logger.warning("REDIS_URL не задан в проде — игровые сессии и rate-limit живут в памяти процесса.")

    for p in problems:
        logger.critical(p)
    if problems and IS_PRODUCTION:
        raise RuntimeError("Небезопасная конфигурация для production: " + "; ".join(problems))
