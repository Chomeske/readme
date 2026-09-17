"""Личные сообщения, комментарии к абзацам и фильтры ленты постов."""

from conftest import auth, make_profile


def test_message_reaches_only_its_recipient(client):
    a = make_profile(client, "111")
    b = make_profile(client, "222", gender="male")
    make_profile(client, "333")  # посторонняя

    r = client.post("/chat/messages", headers=auth("111"), json={
        "to_profile_id": b["id"], "body": "привет, дочитала до конца",
    })
    assert r.status_code == 201

    # посторонняя не получает ничего
    assert client.get("/chat/inbox", headers=auth("333")).json() == []
    # отправитель не получает собственное сообщение обратно
    assert client.get("/chat/inbox", headers=auth("111")).json() == []

    inbox = client.get("/chat/inbox", headers=auth("222")).json()
    assert len(inbox) == 1
    assert inbox[0]["body"] == "привет, дочитала до конца"
    assert inbox[0]["from_profile_id"] == a["id"]


def test_server_forgets_message_after_delivery(client):
    make_profile(client, "111")
    b = make_profile(client, "222", gender="male")

    client.post("/chat/messages", headers=auth("111"), json={"to_profile_id": b["id"], "body": "раз"})

    first = client.get("/chat/inbox", headers=auth("222")).json()
    assert len(first) == 1

    # Повторный запрос пуст: сервер — транзит, историю хранит клиент локально
    second = client.get("/chat/inbox", headers=auth("222")).json()
    assert second == []


def test_messages_keep_order_and_thread(client):
    make_profile(client, "111")
    b = make_profile(client, "222", gender="male")

    for text in ["первое", "второе", "третье"]:
        client.post("/chat/messages", headers=auth("111"), json={"to_profile_id": b["id"], "body": text})

    inbox = client.get("/chat/inbox", headers=auth("222")).json()
    assert [m["body"] for m in inbox] == ["первое", "второе", "третье"]
    assert len({m["thread_id"] for m in inbox}) == 1  # одна беседа, а не три


def test_comment_on_paragraph_becomes_a_conversation(client):
    make_profile(client, "111")
    b = make_profile(client, "222", gender="male")

    r = client.post("/chat/messages", headers=auth("111"), json={
        "to_profile_id": b["id"],
        "body": "вот это место — прям про меня",
        "anchor": "bio",
        "quote": "фрагмент анкеты",
    })
    assert r.status_code == 201
    thread_id = r.json()["thread_id"]

    inbox = client.get("/chat/inbox", headers=auth("222")).json()
    assert inbox[0]["anchor"] == "bio"
    assert inbox[0]["quote"] == "фрагмент анкеты"
    assert inbox[0]["thread_id"] == thread_id

    # Комментарий и последующее сообщение — одна и та же беседа
    client.post("/chat/messages", headers=auth("222"), json={
        "to_profile_id": client.get("/profiles/me", headers=auth("111")).json()["id"],
        "body": "спасибо, что дочитал",
    })
    threads = client.get("/chat/threads", headers=auth("111")).json()
    assert len(threads) == 1 and threads[0]["thread_id"] == thread_id


def test_bad_anchor_is_rejected(client):
    b = make_profile(client, "222", gender="male")
    make_profile(client, "111")
    r = client.post("/chat/messages", headers=auth("111"), json={
        "to_profile_id": b["id"], "body": "х", "anchor": "answer:абв",
    })
    assert r.status_code == 422


def test_cannot_message_self(client):
    me = make_profile(client, "111")
    r = client.post("/chat/messages", headers=auth("111"), json={"to_profile_id": me["id"], "body": "сам себе"})
    assert r.status_code == 400


def test_chat_requires_auth(client):
    assert client.get("/chat/inbox").status_code == 401
    assert client.post("/chat/messages", json={"to_profile_id": 1, "body": "x"}).status_code == 401


def test_threads_show_contact_exchange_state(client):
    a = make_profile(client, "111", username="alice")
    b = make_profile(client, "222", gender="male", username="bob")

    client.post("/chat/messages", headers=auth("111"), json={"to_profile_id": b["id"], "body": "привет"})

    # пока матча нет — обмена контактами в беседе тоже нет
    threads = client.get("/chat/threads", headers=auth("111")).json()
    assert threads[0]["match_id"] is None
    assert threads[0]["other_username"] is None

    client.post("/matches/like", headers=auth("111"), json={"target_profile_id": b["id"]})
    client.post("/matches/like", headers=auth("222"), json={"target_profile_id": a["id"]})

    threads = client.get("/chat/threads", headers=auth("111")).json()
    match_id = threads[0]["match_id"]
    assert match_id is not None
    assert threads[0]["both_consented"] is False
    assert threads[0]["other_username"] is None  # до согласия — не отдаём

    client.post("/matches/consent-share-username", headers=auth("111"), json={"match_id": match_id})
    threads = client.get("/chat/threads", headers=auth("111")).json()
    assert threads[0]["i_consented"] is True and threads[0]["other_username"] is None

    client.post("/matches/consent-share-username", headers=auth("222"), json={"match_id": match_id})
    threads = client.get("/chat/threads", headers=auth("111")).json()
    assert threads[0]["both_consented"] is True
    assert threads[0]["other_username"] == "bob"


def test_blog_feed_filters_by_author_profile_not_post_text(client):
    make_profile(client, "111", bio="обожаю альпинизм и горы", tags=["спорт"])
    make_profile(client, "222", gender="male", bio="читаю только фантастику", tags=["книги"])
    make_profile(client, "333")  # читательница ленты

    client.post("/blog", headers=auth("111"), json={"content": "сегодня варила суп"})
    client.post("/blog", headers=auth("222"), json={"content": "сегодня был альпинизм"})

    # Фильтр по тегу анкеты: попадает пост про суп, потому что фильтруем ЛЮДЕЙ
    by_tag = client.get("/blog", headers=auth("333"), params={"tags": ["спорт"]}).json()
    assert len(by_tag) == 1 and by_tag[0]["content"] == "сегодня варила суп"

    # Слово "альпинизм" есть в тексте поста у 222, но в АНКЕТЕ оно у 111
    by_kw = client.get("/blog", headers=auth("333"), params={"keywords": ["альпинизм"]}).json()
    assert len(by_kw) == 1 and by_kw[0]["content"] == "сегодня варила суп"

    assert len(client.get("/blog", headers=auth("333")).json()) == 2


def test_answer_limit_is_2000(client):
    make_profile(client, "111")
    question_id = client.get("/profiles/questions/list", headers=auth("111")).json()[0]["id"]

    ok = client.put("/profiles/me/answers", headers=auth("111"),
                    json={"question_id": question_id, "answer_text": "я" * 2000})
    assert ok.status_code == 200

    too_long = client.put("/profiles/me/answers", headers=auth("111"),
                          json={"question_id": question_id, "answer_text": "я" * 2001})
    assert too_long.status_code == 422
