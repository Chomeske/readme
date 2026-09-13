import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import schemas, session_store
from app.crud_helpers import get_or_create_user
from app.database import get_db
from app.games import GAMES

router = APIRouter(prefix="/games", tags=["games"])


@router.get("")
def list_games():
    return [g.to_meta() for g in GAMES.values()]


@router.post("/{game_id}/start")
def start_game(game_id: str, payload: schemas.GameStartIn, db: Session = Depends(get_db)):
    game = GAMES.get(game_id)
    if game is None:
        raise HTTPException(404, f"Игра '{game_id}' не найдена")

    if not (game.min_players <= len(payload.player_telegram_ids) <= game.max_players):
        raise HTTPException(400, f"Игре '{game_id}' нужно от {game.min_players} до {game.max_players} игроков")

    player_ids = [get_or_create_user(db, tid).id for tid in payload.player_telegram_ids]
    result = game.start(player_ids)

    session_id = str(uuid.uuid4())
    session_store.set_session(session_id, {
        "game_id": game_id,
        "state": result.state,
        "player_ids": player_ids,
        "player_telegram_ids": payload.player_telegram_ids,
    })

    return {"session_id": session_id, "reply": result.reply, "finished": result.finished, "meta": result.meta}


@router.post("/message")
def send_message(payload: schemas.GameMessageIn, db: Session = Depends(get_db)):
    session = session_store.get_session(payload.session_id)
    if session is None:
        raise HTTPException(404, "Игровая сессия не найдена или истекла (сессии живут 6 часов простоя)")

    game = GAMES[session["game_id"]]
    user = get_or_create_user(db, payload.telegram_id)
    if user.id not in session["player_ids"]:
        raise HTTPException(403, "Ты не участник этой игровой сессии")

    result = game.step(session["state"], user.id, payload.message)
    session["state"] = result.state

    if result.finished:
        session_store.delete_session(payload.session_id)
    else:
        session_store.set_session(payload.session_id, session)

    return {"reply": result.reply, "finished": result.finished, "meta": result.meta}
