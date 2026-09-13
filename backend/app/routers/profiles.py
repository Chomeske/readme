from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud_helpers import get_or_create_tag, get_or_create_user
from app.database import get_db

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _serialize(profile: models.Profile) -> schemas.ProfileOut:
    return schemas.ProfileOut(
        id=profile.id,
        own_gender=profile.own_gender,
        seeking_gender=profile.seeking_gender,
        bio_text=profile.bio_text,
        appearance_text=profile.appearance_text,
        tags=[pt.tag.name for pt in profile.tags],
        is_hidden=profile.is_hidden,
    )


@router.post("", response_model=schemas.ProfileOut)
def create_or_update_profile(payload: schemas.ProfileCreate, db: Session = Depends(get_db)):
    user = get_or_create_user(db, payload.telegram_id)

    profile = user.profile
    if profile is None:
        profile = models.Profile(user_id=user.id, own_gender=payload.own_gender,
                                  seeking_gender=payload.seeking_gender,
                                  bio_text=payload.bio_text,
                                  appearance_text=payload.appearance_text)
        db.add(profile)
    else:
        profile.own_gender = payload.own_gender
        profile.seeking_gender = payload.seeking_gender
        profile.bio_text = payload.bio_text
        profile.appearance_text = payload.appearance_text
        # правка анкеты после жалобы возвращает её в ленту
        profile.is_hidden = False
        db.query(models.ProfileTag).filter(models.ProfileTag.profile_id == profile.id).delete()

    db.commit()
    db.refresh(profile)

    for tag_name in payload.tags:
        tag = get_or_create_tag(db, tag_name)
        db.add(models.ProfileTag(profile_id=profile.id, tag_id=tag.id))
    db.commit()
    db.refresh(profile)

    return _serialize(profile)


@router.get("/{profile_id}", response_model=schemas.ProfileOut)
def get_profile(profile_id: int, db: Session = Depends(get_db)):
    profile = db.query(models.Profile).get(profile_id)
    if profile is None:
        raise HTTPException(404, "Анкета не найдена")
    return _serialize(profile)


@router.post("/{profile_id}/answers")
def submit_compat_answer(profile_id: int, payload: schemas.CompatAnswerIn, db: Session = Depends(get_db)):
    profile = db.query(models.Profile).get(profile_id)
    if profile is None:
        raise HTTPException(404, "Анкета не найдена")
    question = db.query(models.CompatQuestion).get(payload.question_id)
    if question is None:
        raise HTTPException(404, "Вопрос не найден")

    existing = (
        db.query(models.CompatAnswer)
        .filter_by(profile_id=profile_id, question_id=payload.question_id)
        .first()
    )
    if existing:
        existing.answer_text = payload.answer_text
    else:
        db.add(models.CompatAnswer(profile_id=profile_id, question_id=payload.question_id,
                                    answer_text=payload.answer_text))
    db.commit()
    return {"ok": True}


@router.get("/questions/list")
def list_questions(db: Session = Depends(get_db)):
    questions = db.query(models.CompatQuestion).filter_by(active=True).all()
    return [{"id": q.id, "text": q.text, "category": q.category} for q in questions]
