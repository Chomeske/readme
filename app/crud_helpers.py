from sqlalchemy.orm import Session

from app import models


def get_or_create_user(db: Session, telegram_id: str) -> models.User:
    user = db.query(models.User).filter(models.User.telegram_id == telegram_id).first()
    if user is None:
        user = models.User(telegram_id=telegram_id)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def get_or_create_tag(db: Session, name: str) -> models.Tag:
    name = name.strip().lower()
    tag = db.query(models.Tag).filter(models.Tag.name == name).first()
    if tag is None:
        tag = models.Tag(name=name)
        db.add(tag)
        db.commit()
        db.refresh(tag)
    return tag
