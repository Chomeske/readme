"""Функциональные тесты: продуктовая логика работает как задумано."""

from conftest import ADMIN_ID, auth, make_profile, pad_bio


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_create_profile_and_get(client):
    data = make_profile(client, "111", bio="Люблю трейлраннинг и нуар", tags=["спорт", "кино"])
    assert data["bio_text"] == pad_bio("Люблю трейлраннинг и нуар")
    assert set(data["tags"]) == {"спорт", "кино"}
    assert data["seeking_gender"] is None  # необязательно

    me = client.get("/profiles/me", headers=auth("111")).json()
    assert me["id"] == data["id"]

    # username из initData сохранился, но наружу не торчит
    assert "username" not in me


def test_only_two_genders(client):
    r = client.put("/profiles/me", headers=auth("111"), json={"own_gender": "other", "bio_text": "x"})
    assert r.status_code == 422
    r = client.put("/profiles/me", headers=auth("111"), json={"own_gender": "male", "seeking_gender": "other", "bio_text": "x"})
    assert r.status_code == 422


def test_feed_search_is_unrestricted_by_seeking_gender(client):
    """Искать можно кого угодно: seeking_gender — лишь подсказка, не ограничение."""
    make_profile(client, "111", gender="female")
    make_profile(client, "222", gender="female")
    make_profile(client, "333", gender="male")
    client.put("/profiles/me", headers=auth("444"), json={"own_gender": "male", "seeking_gender": "female", "bio_text": pad_bio("x")})

    assert client.get("/feed", headers=auth("444")).json()["total"] == 3            # без фильтра — все
    assert client.get("/feed", headers=auth("444"), params={"gender": "female"}).json()["total"] == 2
    assert client.get("/feed", headers=auth("444"), params={"gender": "male"}).json()["total"] == 1  # вопреки seeking_gender


def test_feed_excludes_self_and_liked(client):
    p1 = make_profile(client, "111")
    make_profile(client, "222")
    make_profile(client, "333")
    assert client.get("/feed", headers=auth("111")).json()["total"] == 2
    assert all(i["id"] != p1["id"] for i in client.get("/feed", headers=auth("111")).json()["items"])

    p2 = client.get("/profiles/me", headers=auth("222")).json()["id"]
    client.post("/matches/like", headers=auth("111"), json={"target_profile_id": p2})
    assert client.get("/feed", headers=auth("111")).json()["total"] == 1
    assert client.get("/feed", headers=auth("111"), params={"exclude_liked": "false"}).json()["total"] == 2


def test_feed_filters_by_tags_and_keywords(client):
    make_profile(client, "a1", bio="обожаю альпинизм в горах", tags=["спорт", "горы"])
    make_profile(client, "a2", bio="читаю только фантастику", tags=["книги"])
    make_profile(client, "me")
    h = auth("me")

    assert client.get("/feed", headers=h, params={"tags": ["спорт"]}).json()["total"] == 1
    assert client.get("/feed", headers=h, params={"tags": [" Спорт "]}).json()["total"] == 1  # нормализация как при сохранении
    assert client.get("/feed", headers=h, params={"tags": ["спорт", "книги"]}).json()["total"] == 0  # AND
    by_kw = client.get("/feed", headers=h, params={"keywords": ["АЛЬПИНИЗМ"]}).json()
    assert by_kw["total"] == 1 and by_kw["items"][0]["bio_text"].startswith("обожаю")
    assert client.get("/feed", headers=h, params={"keywords": ["дайвинг"]}).json()["total"] == 0


def test_profile_edit_unhides_after_report(client):
    p = make_profile(client, "222", gender="male")
    make_profile(client, "333")
    make_profile(client, ADMIN_ID)

    client.post("/reports", headers=auth("333"), json={"target_profile_id": p["id"], "reason": "empty_or_stub"})
    rid = client.get("/reports/pending", headers=auth(ADMIN_ID)).json()[0]["id"]
    client.post(f"/reports/{rid}/hide-profile", headers=auth(ADMIN_ID))

    assert client.get("/profiles/me", headers=auth("222")).json()["is_hidden"] is True
    assert all(i["id"] != p["id"] for i in client.get("/feed", headers=auth("333")).json()["items"])

    edited = make_profile(client, "222", gender="male", bio="исправленный текст")
    assert edited["is_hidden"] is False
    assert any(i["id"] == p["id"] for i in client.get("/feed", headers=auth("333")).json()["items"])


def test_mutual_like_creates_match(client):
    p1 = make_profile(client, "u1", gender="female")
    p2 = make_profile(client, "u2", gender="male")

    r1 = client.post("/matches/like", headers=auth("u1"), json={"target_profile_id": p2["id"]}).json()
    assert r1["matched"] is False
    r2 = client.post("/matches/like", headers=auth("u2"), json={"target_profile_id": p1["id"]}).json()
    assert r2["matched"] is True and r2["match_id"]

    mine = client.get("/matches", headers=auth("u1")).json()
    assert len(mine) == 1 and mine[0]["other_profile_id"] == p2["id"]


def test_like_requires_own_profile_and_not_self(client):
    p1 = make_profile(client, "u1")
    assert client.post("/matches/like", headers=auth("nobody"), json={"target_profile_id": p1["id"]}).status_code == 404
    assert client.post("/matches/like", headers=auth("u1"), json={"target_profile_id": p1["id"]}).status_code == 400


def test_blog_post_create_and_list(client):
    p = make_profile(client, "b1")
    make_profile(client, "b2")
    client.post("/blog", headers=auth("b1"), json={"content": "Первый пост"})
    posts = client.get("/blog", headers=auth("b2")).json()
    assert len(posts) == 1
    assert posts[0]["content"] == "Первый пост"
    assert posts[0]["author_profile_id"] == p["id"]
    assert posts[0]["is_mine"] is False
    assert client.get("/blog", headers=auth("b1")).json()[0]["is_mine"] is True


def test_compat_questions_seeded_and_answerable(client):
    make_profile(client, "q1")
    make_profile(client, "q2")
    questions = client.get("/profiles/questions/list", headers=auth("q1")).json()
    assert len(questions) == 12

    q_id = questions[0]["id"]
    assert client.put("/profiles/me/answers", headers=auth("q1"), json={"question_id": q_id, "answer_text": "секта"}).status_code == 200
    assert client.put("/profiles/me/answers", headers=auth("q1"), json={"question_id": q_id, "answer_text": "секта, определённо"}).status_code == 200
    assert client.put("/profiles/me/answers", headers=auth("q1"), json={"question_id": 99999, "answer_text": "x"}).status_code == 404

    # ответы видны в публичной анкете — ради них всё и затевалось
    my_id = client.get("/profiles/me", headers=auth("q1")).json()["id"]
    public = client.get(f"/profiles/{my_id}", headers=auth("q2")).json()
    assert public["answers"] == [{"question_id": q_id, "question_text": questions[0]["text"], "answer_text": "секта, определённо"}]

    assert client.delete(f"/profiles/me/answers/{q_id}", headers=auth("q1")).status_code == 204
    assert client.get("/profiles/me/answers", headers=auth("q1")).json() == []


def test_delete_profile(client):
    make_profile(client, "d1")
    make_profile(client, "d2")
    assert client.delete("/profiles/me", headers=auth("d1")).status_code == 204
    assert client.get("/profiles/me", headers=auth("d1")).status_code == 404
    assert client.get("/feed", headers=auth("d2")).json()["total"] == 0
