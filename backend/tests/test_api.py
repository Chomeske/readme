import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Изолированная тестовая БД, чтобы не трогать data/app.db
os.environ["DATABASE_URL"] = "sqlite:///./data/test.db"

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_db():
    # Простая изоляция: пересоздаём таблицы перед каждым тестом
    from app.database import Base, engine
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    from app.main import _seed_questions_if_empty
    _seed_questions_if_empty()
    yield


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_create_profile_and_get():
    r = client.post("/profiles", json={
        "telegram_id": "111",
        "own_gender": "female",
        "seeking_gender": "male",
        "bio_text": "Люблю треилраннинг и нуар",
        "tags": ["спорт", "кино"],
    })
    assert r.status_code == 200
    data = r.json()
    assert data["bio_text"] == "Люблю треилраннинг и нуар"
    assert set(data["tags"]) == {"спорт", "кино"}

    r2 = client.get(f"/profiles/{data['id']}")
    assert r2.status_code == 200
    assert r2.json()["id"] == data["id"]


def test_profile_edit_unhides_after_report():
    r = client.post("/profiles", json={
        "telegram_id": "222", "own_gender": "male", "seeking_gender": "female",
        "bio_text": "текст", "tags": [],
    })
    profile_id = r.json()["id"]

    r = client.post("/profiles", json={
        "telegram_id": "333", "own_gender": "female", "seeking_gender": "male",
        "bio_text": "жалобщица", "tags": [],
    })

    rep = client.post("/reports", json={
        "reporter_telegram_id": "333",
        "target_profile_id": profile_id,
        "reason": "empty_or_stub",
    })
    assert rep.status_code == 200

    pending = client.get("/reports/pending").json()
    assert len(pending) == 1
    report_id = pending[0]["id"]

    hide = client.post(f"/reports/{report_id}/hide-profile")
    assert hide.status_code == 200
    assert client.get(f"/profiles/{profile_id}").json()["is_hidden"] is True

    # анкета не должна попадать в ленту, пока скрыта
    feed = client.get("/feed").json()
    assert all(item["id"] != profile_id for item in feed["items"])

    # правка анкеты автором должна её вернуть
    edited = client.post("/profiles", json={
        "telegram_id": "222", "own_gender": "male", "seeking_gender": "female",
        "bio_text": "исправленный текст", "tags": [],
    })
    assert edited.json()["is_hidden"] is False


def test_feed_filters_by_tags_and_keywords():
    client.post("/profiles", json={
        "telegram_id": "a1", "own_gender": "female", "seeking_gender": "male",
        "bio_text": "обожаю альпинизм в горах", "tags": ["спорт", "горы"],
    })
    client.post("/profiles", json={
        "telegram_id": "a2", "own_gender": "female", "seeking_gender": "male",
        "bio_text": "читаю только фантастику", "tags": ["книги"],
    })

    by_tag = client.get("/feed", params={"tags": ["спорт"]}).json()
    assert by_tag["total"] == 1

    by_kw = client.get("/feed", params={"keywords": ["альпинизм"]}).json()
    assert by_kw["total"] == 1
    assert by_kw["items"][0]["bio_text"].startswith("обожаю")

    no_match = client.get("/feed", params={"keywords": ["дайвинг"]}).json()
    assert no_match["total"] == 0


def test_mutual_like_creates_match_and_username_consent_flow():
    client.post("/profiles", json={
        "telegram_id": "u1", "own_gender": "female", "seeking_gender": "male", "bio_text": "x",
    })
    client.post("/profiles", json={
        "telegram_id": "u2", "own_gender": "male", "seeking_gender": "female", "bio_text": "y",
    })

    r1 = client.post("/matches/like", json={"from_telegram_id": "u1", "to_telegram_id": "u2"})
    assert r1.json()["matched"] is False

    r2 = client.post("/matches/like", json={"from_telegram_id": "u2", "to_telegram_id": "u1"})
    assert r2.json()["matched"] is True
    match_id = r2.json()["match_id"]

    c1 = client.post("/matches/consent-share-username", json={"match_id": match_id, "telegram_id": "u1"})
    assert c1.json()["both_consented"] is False

    c2 = client.post("/matches/consent-share-username", json={"match_id": match_id, "telegram_id": "u2"})
    assert c2.json()["both_consented"] is True
    assert set(c2.json()["telegram_ids"]) == {"u1", "u2"}


def test_blog_post_create_and_list():
    client.post("/blog", json={"telegram_id": "b1", "content": "Первый пост"})
    posts = client.get("/blog").json()
    assert len(posts) == 1
    assert posts[0]["content"] == "Первый пост"


def test_games_list_includes_both_seed_games():
    games = client.get("/games").json()
    ids = {g["id"] for g in games}
    assert {"twenty_questions", "truth_or_lie_text"} <= ids


def test_twenty_questions_full_flow():
    start = client.post("/games/twenty_questions/start", json={
        "player_telegram_ids": ["p1", "p2"],
    })
    assert start.status_code == 200
    session_id = start.json()["session_id"]

    # p1 — keeper, загадывает слово
    r = client.post("/games/message", json={
        "session_id": session_id, "telegram_id": "p1", "message": "жираф",
    })
    assert r.json()["finished"] is False

    # p2 угадывает верно
    r2 = client.post("/games/message", json={
        "session_id": session_id, "telegram_id": "p2", "message": "жираф",
    })
    assert r2.json()["finished"] is True
    assert "Угадал" in r2.json()["reply"]


def test_game_rejects_wrong_player():
    start = client.post("/games/twenty_questions/start", json={
        "player_telegram_ids": ["x1", "x2"],
    })
    session_id = start.json()["session_id"]

    # x2 пытается загадать слово вместо x1 (не его очередь)
    r = client.post("/games/message", json={
        "session_id": session_id, "telegram_id": "x2", "message": "кот",
    })
    assert "не твой ход" in r.json()["reply"]


def test_game_session_survives_via_shared_store_not_router_memory():
    """Раньше сессии жили в dict внутри games.py — при пересборке модуля/рестарте
    процесса они бы терялись. Теперь это app.session_store, общий для роутера
    и потенциально для нескольких инстансов процесса (через Redis в проде)."""
    from app import session_store

    start = client.post("/games/truth_or_lie_text/start", json={
        "player_telegram_ids": ["s1", "s2"],
    })
    session_id = start.json()["session_id"]

    # сессия реально лежит в session_store, а не в приватном состоянии роутера
    stored = session_store.get_session(session_id)
    assert stored is not None
    assert stored["game_id"] == "truth_or_lie_text"


def test_compat_questions_seeded_and_answerable():
    questions = client.get("/profiles/questions/list").json()
    assert len(questions) == 12  # столько в SEED_QUESTIONS

    profile = client.post("/profiles", json={
        "telegram_id": "q1", "own_gender": "female", "seeking_gender": "male", "bio_text": "x",
    }).json()

    q_id = questions[0]["id"]
    r = client.post(f"/profiles/{profile['id']}/answers", json={
        "question_id": q_id, "answer_text": "секта, определённо",
    })
    assert r.status_code == 200
