import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import models, rate_limit, schemas, session_store
from app.auth import get_current_user
from app.database import get_db
from app.games import GAMES
from app.routers.profiles import require_own_profile

router = APIRouter(prefix="/games", tags=["games"])

MAX_LOG_LINES = 200


def _session_for_participant(session_id: str, user: models.User) -> dict:
    session = session_store.get_session(session_id)
    # Один и тот же 404 и для несуществующей, и для чужой сессии — не раскрываем существование
    if session is None or user.id not in session["player_ids"]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Игровая сессия не найдена или истекла (сессии живут 6 часов простоя)")
    return session


def _state_out(session_id: str, session: dict, user: models.User) -> schemas.GameStateOut:
    return schemas.GameStateOut(
        session_id=session_id,
        game_id=session["game_id"],
        finished=session["finished"],
        my_turn=(not session["finished"]) and session.get("next_player_id") == user.id,
        log=session["log"],
        meta=session.get("meta", {}),
    )


@router.get("")
def list_games(_: models.User = Depends(get_current_user)):
    return [g.to_meta() for g in GAMES.values()]


@router.post("/{game_id}/start", response_model=schemas.GameStateOut)
def start_game(
    game_id: str,
    payload: schemas.GameStartIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Начать игру с человеком, с которым есть матч. Инициатор — из подписи."""
    rate_limit.check("game_start", user.telegram_id, limit=30, window_seconds=3600)
    require_own_profile(user)

    game = GAMES.get(game_id)
    if game is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Игра не найдена")

    opponent_profile = db.get(models.Profile, payload.opponent_profile_id)
    if opponent_profile is None or opponent_profile.user_id == user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Анкета не найдена")

    a, b = sorted([user.id, opponent_profile.user_id])
    match = db.query(models.Match).filter_by(user_a_id=a, user_b_id=b).first()
    if match is None:
        # Игры — только внутри матча. Иначе это способ писать кому угодно без взаимности.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Играть можно только с теми, с кем есть матч")

    player_ids = [user.id, opponent_profile.user_id]
    if not (game.min_players <= len(player_ids) <= game.max_players):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Неподходящее число игроков для этой игры")

    result = game.start(player_ids)
    session_id = str(uuid.uuid4())
    session = {
        "game_id": game_id,
        "state": result.state,
        "player_ids": player_ids,
        "next_player_id": result.next_player_id,
        "finished": result.finished,
        "log": [result.reply],
        "meta": result.meta,
    }
    session_store.set_session(session_id, session)
    return _state_out(session_id, session, user)


@router.get("/session/{session_id}", response_model=schemas.GameStateOut)
def get_session_state(session_id: str, user: models.User = Depends(get_current_user)):
    """Текущее состояние — для второго игрока и для восстановления после перезагрузки экрана."""
    session = _session_for_participant(session_id, user)
    return _state_out(session_id, session, user)


@router.post("/message", response_model=schemas.GameStateOut)
def send_message(payload: schemas.GameMessageIn, user: models.User = Depends(get_current_user)):
    rate_limit.check("game_message", user.telegram_id, limit=120, window_seconds=600)
    session = _session_for_participant(payload.session_id, user)

    if session["finished"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Игра уже завершена")

    game = GAMES.get(session["game_id"])
    if game is None:  # игру удалили из кода, а сессия в Redis ещё жива
        session_store.delete_session(payload.session_id)
        raise HTTPException(status.HTTP_410_GONE, "Эта игра больше недоступна")

    result = game.step(session["state"], user.id, payload.message)

    if result.rejected:
        # Состояние не меняем, лог не трогаем — просто объясняем, что не так
        raise HTTPException(status.HTTP_409_CONFLICT, result.reply)

    session["state"] = result.state
    session["next_player_id"] = result.next_player_id
    session["finished"] = result.finished
    session["meta"] = result.meta
    session["log"].append(result.reply)
    session["log"] = session["log"][-MAX_LOG_LINES:]

    # Завершённую сессию оставляем в хранилище (с TTL), чтобы второй игрок увидел финал
    session_store.set_session(payload.session_id, session)

    out = _state_out(payload.session_id, session, user)
    if result.private_reply:
        # приватную реплику отдаём только отправителю и не пишем в общий лог
        out.meta = {**out.meta, "private_reply": result.private_reply}
    return out
