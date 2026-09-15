"""Игры: доступ только внутри матча, состояние видят оба, логика доведена до результата."""

from conftest import auth, make_profile


def _matched_pair(client, a="p1", b="p2"):
    pa = make_profile(client, a, gender="female")
    pb = make_profile(client, b, gender="male")
    client.post("/matches/like", headers=auth(a), json={"target_profile_id": pb["id"]})
    client.post("/matches/like", headers=auth(b), json={"target_profile_id": pa["id"]})
    return pa, pb


def _msg(client, who, session_id, text):
    return client.post("/games/message", headers=auth(who), json={"session_id": session_id, "message": text})


def test_games_list_includes_both_seed_games(client):
    make_profile(client, "x")
    ids = {g["id"] for g in client.get("/games", headers=auth("x")).json()}
    assert {"twenty_questions", "truth_or_lie_text"} <= ids


def test_game_requires_match(client):
    make_profile(client, "a")
    pb = make_profile(client, "b")
    r = client.post("/games/twenty_questions/start", headers=auth("a"), json={"opponent_profile_id": pb["id"]})
    assert r.status_code == 403


def test_unknown_game_404(client):
    _, pb = _matched_pair(client)
    assert client.post("/games/nope/start", headers=auth("p1"), json={"opponent_profile_id": pb["id"]}).status_code == 404


def test_twenty_questions_full_flow_with_answers(client):
    _, pb = _matched_pair(client)
    start = client.post("/games/twenty_questions/start", headers=auth("p1"), json={"opponent_profile_id": pb["id"]}).json()
    sid = start["session_id"]
    assert start["my_turn"] is True
    assert client.get(f"/games/session/{sid}", headers=auth("p2")).json()["my_turn"] is False

    # p2 не может загадать вместо p1 — 409, состояние не меняется
    assert _msg(client, "p2", sid, "кот").status_code == 409

    r = _msg(client, "p1", sid, "жираф").json()
    assert r["my_turn"] is False and "жираф" in r["meta"]["private_reply"]
    # секрет не утёк в общий лог
    assert all("жираф" not in line for line in r["log"])
    assert client.get(f"/games/session/{sid}", headers=auth("p2")).json()["my_turn"] is True

    # вопрос → ответ да/нет → ход возвращается
    r = _msg(client, "p2", sid, "Это животное?").json()
    assert r["my_turn"] is False
    assert _msg(client, "p2", sid, "Ещё вопрос?").status_code == 409     # не твой ход
    assert _msg(client, "p1", sid, "может быть").status_code == 409     # только да/нет
    r = _msg(client, "p1", sid, "да").json()
    assert r["meta"]["questions_left"] == 19
    assert client.get(f"/games/session/{sid}", headers=auth("p2")).json()["my_turn"] is True

    # попытка угадать
    r = _msg(client, "p2", sid, "ответ: слон").json()
    assert r["finished"] is False and r["meta"]["questions_left"] == 18
    r = _msg(client, "p2", sid, "Ответ: Жираф").json()
    assert r["finished"] is True and "верно" in r["log"][-1]

    # финал виден второму игроку, сессия не удалена
    st = client.get(f"/games/session/{sid}", headers=auth("p1")).json()
    assert st["finished"] is True and st["my_turn"] is False
    assert _msg(client, "p1", sid, "ещё").status_code == 409


def test_truth_or_lie_full_flow_two_rounds(client):
    _, pb = _matched_pair(client)
    sid = client.post("/games/truth_or_lie_text/start", headers=auth("p1"), json={"opponent_profile_id": pb["id"]}).json()["session_id"]

    assert _msg(client, "p1", sid, "один; два").status_code == 409           # не 3 факта
    r = _msg(client, "p1", sid, "я пилот; у меня 3 кота; я был в Перу").json()
    assert r["my_turn"] is True                                             # ещё отмечать ложь
    assert all("пилот" not in line for line in r["log"])                     # факты пока не показаны
    assert _msg(client, "p1", sid, "5").status_code == 409
    r = _msg(client, "p1", sid, "2").json()
    assert "3 кота" in r["log"][-1] and r["my_turn"] is False

    r = _msg(client, "p2", sid, "2").json()                                  # угадал
    assert "Верно" in r["log"][-1] and r["finished"] is False
    assert r["meta"]["round"] == 2 and r["meta"]["score"] == {"Игрок 1": 0, "Игрок 2": 1}
    assert r["my_turn"] is True                                              # теперь p2 пишет факты

    _msg(client, "p2", sid, "а; б; в")
    _msg(client, "p2", sid, "1")
    r = _msg(client, "p1", sid, "3").json()                                  # не угадал
    assert r["finished"] is True and "Победил(а) Игрок 2" in r["log"][-1]
    assert r["meta"]["score"] == {"Игрок 1": 0, "Игрок 2": 2}


def test_outsider_cannot_see_or_join_session(client):
    _, pb = _matched_pair(client)
    make_profile(client, "p3")
    sid = client.post("/games/twenty_questions/start", headers=auth("p1"), json={"opponent_profile_id": pb["id"]}).json()["session_id"]
    assert client.get(f"/games/session/{sid}", headers=auth("p3")).status_code == 404
    assert _msg(client, "p3", sid, "кот").status_code == 404


def test_no_internal_ids_in_game_text(client):
    _, pb = _matched_pair(client)
    r = client.post("/games/truth_or_lie_text/start", headers=auth("p1"), json={"opponent_profile_id": pb["id"]}).json()
    assert "Игрок 1" in r["log"][0]
    assert "state" not in r and "player_ids" not in r
