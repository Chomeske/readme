from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models


def get_or_create_user(db: Session, telegram_id: str) -> models.User:
    """
    telegram_id сюда попадает ТОЛЬКО из проверенного initData (см. auth.py).
    Обрабатывает гонку: два первых запроса одного юзера параллельно → один
    из INSERT'ов упадёт на unique — перечитываем вместо 500.
    """
    user = db.query(models.User).filter(models.User.telegram_id == telegram_id).first()
    if user is not None:
        return user
    user = models.User(telegram_id=telegram_id)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        user = db.query(models.User).filter(models.User.telegram_id == telegram_id).first()
        if user is None:  # практически невозможно, но лучше явная ошибка, чем None дальше
            raise
        return user
    db.refresh(user)
    return user


def get_or_create_tag(db: Session, name: str) -> models.Tag:
    # name уже нормализован валидатором схемы (lower, схлопнутые пробелы)
    tag = db.query(models.Tag).filter(models.Tag.name == name).first()
    if tag is not None:
        return tag
    tag = models.Tag(name=name)
    db.add(tag)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        tag = db.query(models.Tag).filter(models.Tag.name == name).first()
        if tag is None:
            raise
        return tag
    db.refresh(tag)
    return tag


def escape_like(value: str) -> str:
    """Экранирует спецсимволы LIKE, чтобы '%' и '_' в пользовательском вводе искались буквально."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def serialize_answers(profile: models.Profile) -> list[dict]:
    return [
        {"question_id": a.question_id, "question_text": a.question.text, "answer_text": a.answer_text}
        for a in profile.answers
        if a.question is not None and a.question.active
    ]
