import hashlib
import hmac
import json
import os
import sys
import time
from urllib.parse import urlencode

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Изолированная тестовая БД и тестовая конфигурация — ДО импорта app
os.environ["DATABASE_URL"] = "sqlite:///./data/test.db"
os.environ["ENV"] = "test"
os.environ["BOT_TOKEN"] = "1234567890:TEST_TOKEN_not_real_but_valid_for_hmac"
os.environ["ADMIN_TELEGRAM_IDS"] = "900001"
os.environ.pop("REDIS_URL", None)
os.environ.pop("DEV_AUTH_BYPASS", None)

import pytest
from fastapi.testclient import TestClient

from app import rate_limit
from app.main import app, _seed_questions_if_empty

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = "900001"


def tg_id(alias: str) -> int:
    """Telegram ID — числа. В тестах удобно писать 'u1'/'p2' — превращаем в стабильное число."""
    if alias.isdigit():
        return int(alias)
    return 500_000_000 + int.from_bytes(alias.encode(), "big") % 400_000_000


def make_init_data(telegram_id: str, *, username: str | None = None, token: str = BOT_TOKEN,
                   auth_date: int | None = None, tamper_id: str | None = None) -> str:
    """Собирает initData ровно так, как это делает Telegram. tamper_id — подменить id ПОСЛЕ подписи."""
    user = {"id": tg_id(telegram_id), "first_name": "T"}
    if username:
        user["username"] = username
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAH-test",
        "user": json.dumps(user, separators=(",", ":"), ensure_ascii=False),
    }
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, data_check_string.encode(), hashlib.sha256).hexdigest()
    if tamper_id is not None:
        user["id"] = tg_id(tamper_id)
        fields["user"] = json.dumps(user, separators=(",", ":"), ensure_ascii=False)
    return urlencode(fields)


def auth(telegram_id: str, username: str | None = None) -> dict[str, str]:
    return {"Authorization": f"tma {make_init_data(telegram_id, username=username)}"}


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def clean_db():
    from app.database import Base, engine
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    _seed_questions_if_empty()
    rate_limit.reset_for_tests()
    yield


_PAD_FILLER = (
    " Дальше — текст, которым тесты добивают анкету до минимальной длины, "
    "потому что анкета короче трёхсот символов в этом приложении не считается анкетой. "
)


def pad_bio(bio: str) -> str:
    """Добивает текст до минимальной длины анкеты, сохраняя исходное начало —
    чтобы поиск по ключевым словам в тестах продолжал работать."""
    from app.schemas import MIN_BIO_CHARS
    while len(bio) < MIN_BIO_CHARS:
        bio += _PAD_FILLER
    return bio.strip()  # сервер сам обрезает хвостовые пробелы — делаем так же, чтобы сравнения сходились


def make_profile(client, telegram_id: str, gender: str = "female", bio: str = "текст обо мне",
                 tags: list[str] | None = None, username: str | None = None) -> dict:
    r = client.put("/profiles/me", headers=auth(telegram_id, username), json={
        "own_gender": gender, "bio_text": pad_bio(bio), "tags": tags or [],
    })
    assert r.status_code == 200, r.text
    return r.json()
