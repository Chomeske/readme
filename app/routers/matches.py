from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, notify, rate_limit, schemas
from app.auth import get_current_user
from app.database import get_db
from app.routers.profiles import require_own_profile

router = APIRouter(prefix="/matches", tags=["matches"])


def _find_match(db: Session, user_id_1: int, user_id_2: int) -> models.Match | None:
    a, b = sorted([user_id_1, user_id_2])
    return db.query(models.Match).filter_by(user_a_id=a, user_b_id=b).first()


def _match_for_participant(db: Session, match_id: int, user: models.User) -> models.Match:
    match = db.get(models.Match, match_id)
    # 404 и для чужого матча — не раскрываем, что такой id вообще существует
    if match is None or user.id not in (match.user_a_id, match.user_b_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Матч не найден")
    return match


def _serialize_match(db: Session, match: models.Match, me: models.User) -> schemas.MatchOut:
    i_am_a = match.user_a_id == me.id
    other_id = match.user_b_id if i_am_a else match.user_a_id
    other = db.get(models.User, other_id)
    both = match.a_consented_username_share and match.b_consented_username_share
    return schemas.MatchOut(
        match_id=match.id,
        other_profile_id=other.profile.id if other and other.profile and not other.profile.is_hidden else None,
        i_consented=match.a_consented_username_share if i_am_a else match.b_consented_username_share,
        both_consented=both,
        # @username раскрывается ТОЛЬКО при согласии обеих сторон, и только участнику
        other_username=(other.username if (both and other) else None),
    )


@router.post("/like", response_model=schemas.LikeOut)
def like_profile(
    payload: schemas.LikeIn,
    background: BackgroundTasks,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Лайкнуть анкету. Кто лайкает — из подписи. Взаимный лайк = матч."""
    rate_limit.check("like", user.telegram_id, limit=100, window_seconds=3600)
    require_own_profile(user)  # без своей анкеты лайкать нельзя — иначе анонимный сбор матчей

    target = db.get(models.Profile, payload.target_profile_id)
    if target is None or target.is_hidden:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Анкета не найдена")
    if target.user_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Нельзя лайкнуть себя")

    existing_like = db.query(models.Like).filter_by(from_user_id=user.id, to_user_id=target.user_id).first()
    if existing_like is None:
        db.add(models.Like(from_user_id=user.id, to_user_id=target.user_id))
        try:
            db.commit()
        except IntegrityError:  # гонка двойного клика
            db.rollback()

    target_user = db.get(models.User, target.user_id)

    reciprocal = db.query(models.Like).filter_by(from_user_id=target.user_id, to_user_id=user.id).first()
    if reciprocal is None:
        if existing_like is None and target_user:
            background.add_task(notify.notify_new_like, target_user.telegram_id)
        return schemas.LikeOut(matched=False)

    match = _find_match(db, user.id, target.user_id)
    if match is None:
        a, b = sorted([user.id, target.user_id])
        match = models.Match(user_a_id=a, user_b_id=b)
        db.add(match)
        try:
            db.commit()
        except IntegrityError:  # оба лайкнули одновременно
            db.rollback()
            match = _find_match(db, user.id, target.user_id)
        else:
            db.refresh(match)

    if target_user:
        background.add_task(notify.notify_match, target_user.telegram_id)
        background.add_task(notify.notify_match, user.telegram_id)

    return schemas.LikeOut(matched=True, match_id=match.id if match else None)


@router.delete("/like/{target_profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def unlike_profile(target_profile_id: int, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    target = db.get(models.Profile, target_profile_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Анкета не найдена")
    db.query(models.Like).filter_by(from_user_id=user.id, to_user_id=target.user_id).delete()
    db.commit()


@router.get("", response_model=list[schemas.MatchOut])
def list_my_matches(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    matches = (
        db.query(models.Match)
        .filter(or_(models.Match.user_a_id == user.id, models.Match.user_b_id == user.id))
        .order_by(models.Match.created_at.desc())
        .all()
    )
    return [_serialize_match(db, m, user) for m in matches]


@router.get("/{match_id}", response_model=schemas.MatchOut)
def get_match(match_id: int, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _serialize_match(db, _match_for_participant(db, match_id, user), user)


@router.post("/consent-share-username", response_model=schemas.MatchOut)
def consent_share_username(
    payload: schemas.ConsentShareIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Явное согласие на обмен @username — от СЕБЯ, за себя. Чужое согласие поставить нельзя."""
    match = _match_for_participant(db, payload.match_id, user)
    if user.id == match.user_a_id:
        match.a_consented_username_share = True
    else:
        match.b_consented_username_share = True
    db.commit()
    return _serialize_match(db, match, user)


@router.delete("/consent-share-username/{match_id}", response_model=schemas.MatchOut)
def revoke_consent(match_id: int, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Отозвать своё согласие (пока вторая сторона ещё не согласилась — иначе контакт уже показан)."""
    match = _match_for_participant(db, match_id, user)
    if user.id == match.user_a_id:
        match.a_consented_username_share = False
    else:
        match.b_consented_username_share = False
    db.commit()
    return _serialize_match(db, match, user)
