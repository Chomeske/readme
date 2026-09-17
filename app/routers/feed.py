from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from app import models, schemas
from app.auth import get_current_user
from app.crud_helpers import escape_like
from app.database import get_db

router = APIRouter(prefix="/feed", tags=["feed"])

MAX_FILTER_ITEMS = 10
MAX_KEYWORD_LEN = 60


@router.get("")
def get_feed(
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
    gender: models.Gender | None = Query(
        default=None,
        description="Показывать анкеты только этого пола. Не задан — показываем всех "
                    "(с учётом mutual_interest, см. ниже).",
    ),
    tags: list[str] | None = Query(default=None, max_length=MAX_FILTER_ITEMS, description="Все перечисленные теги должны присутствовать"),
    keywords: list[str] | None = Query(default=None, max_length=MAX_FILTER_ITEMS, description="Все слова должны встречаться в тексте о себе или внешности"),
    exclude_liked: bool = Query(default=True, description="Не показывать тех, кого уже лайкнул"),
    mutual_interest: bool = Query(
        default=True,
        description="Не показывать анкеты тех, кто своим seeking_gender явно не ищет твой пол "
                    "(если у анкеты seeking_gender не задан — она видна всем). Отключается явным "
                    "запросом, если когда-нибудь понадобится показать вообще всех.",
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
):
    query = (
        db.query(models.Profile)
        .options(selectinload(models.Profile.tags).selectinload(models.ProfileTag.tag))
        .filter(models.Profile.is_hidden.is_(False))
        .filter(models.Profile.user_id != user.id)  # себя в ленте не показываем
    )

    if gender is not None:
        query = query.filter(models.Profile.own_gender == gender)

    # Анкета видна тебе, только если её автор либо не указал(а) предпочтение
    # (seeking_gender is None — "кого угодно"), либо прямо ищет твой пол.
    # Это НЕ ограничивает то, кого ты можешь искать сам(а) — только скрывает
    # тех, кому ты заведомо неинтересна(ен) по её/его собственной анкете.
    # Требует, чтобы у тебя самой/самого была заполнена анкета (иначе неизвестно,
    # какой у тебя own_gender, — тогда фильтр просто не применяется).
    if mutual_interest and user.profile is not None:
        query = query.filter(
            or_(
                models.Profile.seeking_gender.is_(None),
                models.Profile.seeking_gender == user.profile.own_gender,
            )
        )

    if tags:
        for raw in tags:
            name = " ".join(raw.strip().lower().split())
            if not name:
                continue
            query = query.filter(models.Profile.tags.any(models.ProfileTag.tag.has(name=name)))

    if keywords:
        for raw in keywords:
            kw = raw.strip()[:MAX_KEYWORD_LEN]
            if not kw:
                continue
            pattern = f"%{escape_like(kw.lower())}%"
            # lower() + like, а не ilike: в SQLite ilike не понимает кириллицу,
            # а lower() мы подменили на юникодный (см. database.py)
            query = query.filter(
                func.lower(models.Profile.bio_text).like(pattern, escape="\\")
                | func.lower(func.coalesce(models.Profile.appearance_text, "")).like(pattern, escape="\\")
            )

    if exclude_liked:
        liked_subq = db.query(models.Like.to_user_id).filter(models.Like.from_user_id == user.id)
        query = query.filter(~models.Profile.user_id.in_(liked_subq))

    total = query.count()
    profiles = query.order_by(models.Profile.updated_at.desc(), models.Profile.id.desc()).offset(offset).limit(limit).all()

    return {
        "total": total,
        "items": [
            {
                "id": p.id,
                "own_gender": p.own_gender,
                "name": p.name,
                "city": p.city,
                "age": p.age,
                "bio_text": p.bio_text,
                "appearance_text": p.appearance_text,
                "tags": [pt.tag.name for pt in p.tags],
            }
            for p in profiles
        ],
    }
