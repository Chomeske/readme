"""
Тесты безопасности. Каждый тест — это конкретная атака из аудита,
которая раньше проходила. Теперь должна отбиваться.
"""

import time

from conftest import ADMIN_ID, auth, make_init_data, make_profile, pad_bio


# ---------- аутентификация: подпись Telegram ----------

def test_no_auth_header_is_401(client):
    assert client.get("/profiles/me").status_code == 401
    assert client.get("/feed").status_code == 401
    assert client.get("/blog").status_code == 401
    assert client.get("/games").status_code == 401
    assert client.post("/matches/like", json={"target_profile_id": 1}).status_code == 401


def test_tampered_user_id_after_signing_is_rejected(client):
    """Главная атака: подписали initData за 111, подменили id на 222."""
    forged = make_init_data("111", tamper_id="222")
    r = client.get("/profiles/me", headers={"Authorization": f"tma {forged}"})
    assert r.status_code == 401
    assert "подпись" in r.json()["detail"]


def test_signature_with_wrong_bot_token_is_rejected(client):
    forged = make_init_data("111", token="0000:another_bot_token")
    r = client.get("/profiles/me", headers={"Authorization": f"tma {forged}"})
    assert r.status_code == 401


def test_expired_init_data_is_rejected(client):
    old = make_init_data("111", auth_date=int(time.time()) - 3 * 24 * 3600)
    r = client.get("/profiles/me", headers={"Authorization": f"tma {old}"})
    assert r.status_code == 401
    assert "устарел" in r.json()["detail"]


def test_garbage_init_data_is_rejected(client):
    for bad in ["", "hash=abc", "user=%7B%22id%22%3A1%7D", "a=1&a=2&hash=x", "x" * 9000]:
        r = client.get("/profiles/me", headers={"Authorization": f"tma {bad}"})
        assert r.status_code == 401, bad


def test_dev_bypass_header_is_ignored_without_flag(client):
    """DEV_AUTH_BYPASS выключен → заголовок X-Dev-Telegram-Id ничего не даёт."""
    r = client.get("/profiles/me", headers={"X-Dev-Telegram-Id": "111"})
    assert r.status_code == 401


def test_telegram_id_in_body_is_ignored(client):
    """Старый вектор: telegram_id в теле. Теперь поле просто не существует — личность из подписи."""
    make_profile(client, "111", bio="оригинал")
    r = client.put("/profiles/me", headers=auth("222"), json={
        "telegram_id": "111", "own_gender": "male", "bio_text": pad_bio("перезапись"),
    })
    assert r.status_code == 200
    # анкета 111 не тронута, у 222 появилась своя
    assert client.get("/profiles/me", headers=auth("111")).json()["bio_text"] == pad_bio("оригинал")
    assert client.get("/profiles/me", headers=auth("222")).json()["bio_text"] == pad_bio("перезапись")


# ---------- IDOR: чужие объекты ----------

def test_cannot_answer_questions_on_someone_elses_profile(client):
    make_profile(client, "111")
    make_profile(client, "222")
    q = client.get("/profiles/questions/list", headers=auth("222")).json()[0]["id"]
    # эндпоинт с чужим profile_id больше не существует — только /me/answers
    r = client.put("/profiles/me/answers", headers=auth("222"), json={"question_id": q, "answer_text": "моё"})
    assert r.status_code == 200
    assert client.get("/profiles/me/answers", headers=auth("111")).json() == []
    assert len(client.get("/profiles/me/answers", headers=auth("222")).json()) == 1


def test_cannot_forge_mutual_like(client):
    """Атакующий 333 не может поставить лайк от имени 111 → матч с жертвой невозможен."""
    p111 = make_profile(client, "111")
    make_profile(client, "333")
    r = client.post("/matches/like", headers=auth("333"), json={"target_profile_id": p111["id"]})
    assert r.json() == {"matched": False, "match_id": None}
    assert client.get("/matches", headers=auth("333")).json() == []
    assert client.get("/matches", headers=auth("111")).json() == []


def test_cannot_consent_for_other_side_and_username_stays_hidden(client):
    p1 = make_profile(client, "111", gender="female", username="alice_real")
    p2 = make_profile(client, "222", gender="male", username="bob_real")
    make_profile(client, "333")

    client.post("/matches/like", headers=auth("111"), json={"target_profile_id": p2["id"]})
    match_id = client.post("/matches/like", headers=auth("222"), json={"target_profile_id": p1["id"]}).json()["match_id"]

    # посторонний не видит матч и не может дать согласие
    assert client.get(f"/matches/{match_id}", headers=auth("333")).status_code == 404
    assert client.post("/matches/consent-share-username", headers=auth("333"), json={"match_id": match_id}).status_code == 404

    # одна сторона согласилась — username второй НЕ раскрыт
    r = client.post("/matches/consent-share-username", headers=auth("111"), json={"match_id": match_id}).json()
    assert r["i_consented"] is True and r["both_consented"] is False and r["other_username"] is None
    # и вторая сторона не видит username первой, пока сама не согласилась
    assert client.get(f"/matches/{match_id}", headers=auth("222")).json()["other_username"] is None

    # только после обоих согласий — и каждому виден ТОЛЬКО собеседник
    r2 = client.post("/matches/consent-share-username", headers=auth("222"), json={"match_id": match_id}).json()
    assert r2["both_consented"] is True and r2["other_username"] == "alice_real"
    assert client.get(f"/matches/{match_id}", headers=auth("111")).json()["other_username"] == "bob_real"


def test_cannot_delete_someone_elses_blog_post(client):
    make_profile(client, "111")
    make_profile(client, "222")
    post_id = client.post("/blog", headers=auth("111"), json={"content": "моё"}).json()["id"]
    assert client.delete(f"/blog/{post_id}", headers=auth("222")).status_code == 404
    assert len(client.get("/blog", headers=auth("222")).json()) == 1
    assert client.delete(f"/blog/{post_id}", headers=auth("111")).status_code == 204


def test_blog_does_not_leak_internal_user_id(client):
    make_profile(client, "111")
    client.post("/blog", headers=auth("111"), json={"content": "x"})
    post = client.get("/blog", headers=auth("111")).json()[0]
    assert "user_id" not in post
    assert "telegram_id" not in post


def test_hidden_profile_not_readable_by_others(client):
    p = make_profile(client, "111")
    make_profile(client, "222")
    make_profile(client, ADMIN_ID)
    client.post("/reports", headers=auth("222"), json={"target_profile_id": p["id"], "reason": "abuse"})
    rid = client.get("/reports/pending", headers=auth(ADMIN_ID)).json()[0]["id"]
    client.post(f"/reports/{rid}/hide-profile", headers=auth(ADMIN_ID))

    assert client.get(f"/profiles/{p['id']}", headers=auth("222")).status_code == 404
    assert client.get("/profiles/me", headers=auth("111")).json()["is_hidden"] is True  # автор видит


def test_public_profile_has_no_service_fields(client):
    p = make_profile(client, "111")
    make_profile(client, "222")
    data = client.get(f"/profiles/{p['id']}", headers=auth("222")).json()
    for forbidden in ("is_hidden", "user_id", "telegram_id", "seeking_gender"):
        assert forbidden not in data


# ---------- модерация ----------

def test_moderation_endpoints_hidden_from_non_admins(client):
    p = make_profile(client, "111")
    make_profile(client, "222")
    client.post("/reports", headers=auth("222"), json={"target_profile_id": p["id"], "reason": "abuse"})

    # для обычного пользователя админских ручек «не существует»
    assert client.get("/reports/pending", headers=auth("222")).status_code == 404
    assert client.post("/reports/1/hide-profile", headers=auth("222")).status_code == 404
    assert client.post("/reports/1/dismiss", headers=auth("111")).status_code == 404  # жертва не закроет жалобу на себя
    assert client.get(f"/profiles/{p['id']}", headers=auth("222")).status_code == 200  # анкета не скрыта


def test_admin_can_moderate(client):
    p = make_profile(client, "111")
    make_profile(client, "222")
    make_profile(client, ADMIN_ID)
    client.post("/reports", headers=auth("222"), json={"target_profile_id": p["id"], "reason": "empty_or_stub"})
    pending = client.get("/reports/pending", headers=auth(ADMIN_ID)).json()
    assert len(pending) == 1 and pending[0]["reports_on_same_profile"] == 1
    assert client.post(f"/reports/{pending[0]['id']}/hide-profile", headers=auth(ADMIN_ID)).status_code == 200
    assert client.get("/reports/pending", headers=auth(ADMIN_ID)).json() == []


def test_report_flood_is_deduplicated(client):
    p = make_profile(client, "111")
    make_profile(client, "222")
    make_profile(client, ADMIN_ID)
    for _ in range(5):
        client.post("/reports", headers=auth("222"), json={"target_profile_id": p["id"], "reason": "abuse"})
    assert len(client.get("/reports/pending", headers=auth(ADMIN_ID)).json()) == 1


def test_cannot_report_self(client):
    p = make_profile(client, "111")
    assert client.post("/reports", headers=auth("111"), json={"target_profile_id": p["id"], "reason": "abuse"}).status_code == 400


# ---------- ввод ----------

def test_like_wildcards_are_escaped_in_search(client):
    make_profile(client, "111", bio="люблю горы")
    make_profile(client, "222", bio="100% кофеман")
    make_profile(client, "333", bio="ищу")
    # '%' раньше матчил всё
    r = client.get("/feed", headers=auth("333"), params={"keywords": ["%"]}).json()
    assert r["total"] == 1 and r["items"][0]["bio_text"].startswith("100% кофеман")
    # '_' раньше матчил любой символ
    assert client.get("/feed", headers=auth("333"), params={"keywords": ["_"]}).json()["total"] == 0


def test_feed_rejects_bad_pagination_and_gender(client):
    make_profile(client, "111")
    assert client.get("/feed", headers=auth("111"), params={"offset": -1}).status_code == 422
    assert client.get("/feed", headers=auth("111"), params={"limit": 0}).status_code == 422
    assert client.get("/feed", headers=auth("111"), params={"gender": "other"}).status_code == 422
    assert client.get("/feed", headers=auth("111"), params={"keywords": ["a"] * 11}).status_code == 422


def test_tag_limits_and_validation(client):
    r = client.put("/profiles/me", headers=auth("111"), json={
        "own_gender": "female", "bio_text": pad_bio("x"), "tags": [f"t{i}" for i in range(31)],
    })
    assert r.status_code == 422
    r = client.put("/profiles/me", headers=auth("111"), json={
        "own_gender": "female", "bio_text": pad_bio("x"), "tags": ["<script>alert(1)</script>"],
    })
    assert r.status_code == 422
    r = client.put("/profiles/me", headers=auth("111"), json={
        "own_gender": "female", "bio_text": pad_bio("x"), "tags": ["  Спорт  ", "спорт", "Го-ры"],
    })
    assert r.status_code == 200 and r.json()["tags"] == ["спорт", "го-ры"]


def test_control_chars_stripped_from_text(client):
    r = make_profile(client, "111", bio="привет\x00мир\x07")
    assert r["bio_text"].startswith("приветмир") and "\x00" not in r["bio_text"]


def test_rate_limit_on_blog_posts(client):
    make_profile(client, "111")
    codes = [client.post("/blog", headers=auth("111"), json={"content": f"п{i}"}).status_code for i in range(12)]
    assert codes.count(201) == 10 and codes.count(429) == 2


def test_docs_are_reachable_in_non_production(client):
    # В тестовом окружении docs открыты (DISABLE_DOCS=0 по умолчанию для не-production)
    assert client.get("/openapi.json").status_code == 200


def test_security_headers_present(client):
    r = client.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Cache-Control"] == "no-store"
