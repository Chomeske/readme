from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import models, rate_limit, schemas
from app.auth import get_current_user
from app.crud_helpers import get_or_create_tag, serialize_answers
from app.database import get_db

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _serialize_own(profile: models.Profile) -> schemas.ProfileOut:
    return schemas.ProfileOut(
        id=profile.id,
        own_gender=profile.own_gender,
        seeking_gender=profile.seeking_gender,
        name=profile.name,
        city=profile.city,
        age=profile.age,
        bio_text=profile.bio_text,
        appearance_text=profile.appearance_text,
        tags=[pt.tag.name for pt in profile.tags],
        is_hidden=profile.is_hidden,
    )


def _serialize_public(profile: models.Profile) -> schemas.ProfilePublicOut:
    return schemas.ProfilePublicOut(
        id=profile.id,
        own_gender=profile.own_gender,
        name=profile.name,
        city=profile.city,
        age=profile.age,
        bio_text=profile.bio_text,
        appearance_text=profile.appearance_text,
        tags=[pt.tag.name for pt in profile.tags],
        answers=[schemas.CompatAnswerOut(**a) for a in serialize_answers(profile)],
    )


def require_own_profile(user: models.User) -> models.Profile:
    if user.profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Сначала заполни свою анкету")
    return user.profile


# ----- своя анкета -----

@router.get("/me", response_model=schemas.ProfileOut)
def get_my_profile(user: models.User = Depends(get_current_user)):
    return _serialize_own(require_own_profile(user))


@router.put("/me", response_model=schemas.ProfileOut)
def create_or_update_my_profile(
    payload: schemas.ProfileIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Создать или обновить СВОЮ анкету. Чью — определяется подписью, а не телом запроса."""
    rate_limit.check("profile_update", user.telegram_id, limit=20, window_seconds=600)

    profile = user.profile
    if profile is None:
        profile = models.Profile(user_id=user.id)
        db.add(profile)

    profile.own_gender = payload.own_gender
    profile.seeking_gender = payload.seeking_gender
    profile.name = payload.name
    profile.city = payload.city
    profile.age = payload.age
    profile.bio_text = payload.bio_text
    profile.appearance_text = payload.appearance_text
    # правка анкеты после жалобы возвращает её в ленту — это осознанное продуктовое
    # решение (не бан). Теперь снять скрытие может только сам автор.
    profile.is_hidden = False
    db.flush()

    db.query(models.ProfileTag).filter(models.ProfileTag.profile_id == profile.id).delete()
    for tag_name in payload.tags:
        tag = get_or_create_tag(db, tag_name)
        db.add(models.ProfileTag(profile_id=profile.id, tag_id=tag.id))

    db.commit()
    db.refresh(profile)
    return _serialize_own(profile)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_profile(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Удалить свою анкету (лайки/матчи остаются привязаны к user, анкета исчезает из ленты)."""
    profile = require_own_profile(user)
    db.delete(profile)
    db.commit()


# ----- ответы на вопросы совместимости -----

@router.get("/questions/list")
def list_questions(_: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    questions = db.query(models.CompatQuestion).filter_by(active=True).order_by(models.CompatQuestion.id).all()
    return [{"id": q.id, "text": q.text, "category": q.category} for q in questions]


@router.get("/me/answers", response_model=list[schemas.CompatAnswerOut])
def my_answers(user: models.User = Depends(get_current_user)):
    return serialize_answers(require_own_profile(user))


@router.put("/me/answers")
def submit_my_answer(
    payload: schemas.CompatAnswerIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Ответить на вопрос — только в СВОЕЙ анкете."""
    rate_limit.check("answer", user.telegram_id, limit=60, window_seconds=600)
    profile = require_own_profile(user)

    question = db.get(models.CompatQuestion, payload.question_id)
    if question is None or not question.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Вопрос не найден")

    existing = (
        db.query(models.CompatAnswer)
        .filter_by(profile_id=profile.id, question_id=payload.question_id)
        .first()
    )
    if existing:
        existing.answer_text = payload.answer_text
    else:
        db.add(models.CompatAnswer(profile_id=profile.id, question_id=payload.question_id,
                                    answer_text=payload.answer_text))
    db.commit()
    return {"ok": True}


@router.delete("/me/answers/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_answer(question_id: int, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = require_own_profile(user)
    db.query(models.CompatAnswer).filter_by(profile_id=profile.id, question_id=question_id).delete()
    db.commit()


# ----- чужая анкета -----

@router.get("/{profile_id}", response_model=schemas.ProfilePublicOut)
def get_public_profile(
    profile_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Публичный вид чужой анкеты. Скрытые по жалобе анкеты недоступны никому, кроме автора."""
    profile = db.get(models.Profile, profile_id)
    if profile is None or (profile.is_hidden and profile.user_id != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Анкета не найдена")
    return _serialize_public(profile)
