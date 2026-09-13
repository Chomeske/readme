from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud_helpers import get_or_create_user
from app.database import get_db

router = APIRouter(prefix="/matches", tags=["matches"])


@router.post("/like")
def like_user(payload: schemas.LikeIn, db: Session = Depends(get_db)):
    from_user = get_or_create_user(db, payload.from_telegram_id)
    to_user = get_or_create_user(db, payload.to_telegram_id)

    existing_like = (
        db.query(models.Like)
        .filter_by(from_user_id=from_user.id, to_user_id=to_user.id)
        .first()
    )
    if existing_like is None:
        db.add(models.Like(from_user_id=from_user.id, to_user_id=to_user.id))
        db.commit()

    reciprocal = (
        db.query(models.Like)
        .filter_by(from_user_id=to_user.id, to_user_id=from_user.id)
        .first()
    )

    if reciprocal is None:
        return {"matched": False}

    # взаимный лайк — проверяем/создаём матч (пара всегда в одном порядке id для уникальности)
    user_a_id, user_b_id = sorted([from_user.id, to_user.id])
    match = db.query(models.Match).filter_by(user_a_id=user_a_id, user_b_id=user_b_id).first()
    if match is None:
        match = models.Match(user_a_id=user_a_id, user_b_id=user_b_id)
        db.add(match)
        db.commit()
        db.refresh(match)

    return {"matched": True, "match_id": match.id}


@router.post("/consent-share-username")
def consent_share_username(payload: schemas.ConsentShareIn, db: Session = Depends(get_db)):
    """Явное согласие на обмен @username — отдельное от матча действие, с каждой стороны."""
    match = db.query(models.Match).get(payload.match_id)
    if match is None:
        raise HTTPException(404, "Матч не найден")

    user = get_or_create_user(db, payload.telegram_id)
    if user.id == match.user_a_id:
        match.a_consented_username_share = True
    elif user.id == match.user_b_id:
        match.b_consented_username_share = True
    else:
        raise HTTPException(403, "Пользователь не участник этого матча")

    db.commit()

    both_consented = match.a_consented_username_share and match.b_consented_username_share
    result = {"both_consented": both_consented}
    if both_consented:
        user_a = db.query(models.User).get(match.user_a_id)
        user_b = db.query(models.User).get(match.user_b_id)
        result["telegram_ids"] = [user_a.telegram_id, user_b.telegram_id]
    return result
