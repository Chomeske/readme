from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import models
from app.database import get_db

router = APIRouter(prefix="/feed", tags=["feed"])


@router.get("")
def get_feed(
    db: Session = Depends(get_db),
    tags: list[str] | None = Query(default=None, description="Фильтр по тегам, можно несколько"),
    keywords: list[str] | None = Query(default=None, description="Ключевые слова в тексте анкеты"),
    seeking_gender: str | None = Query(default=None),
    limit: int = Query(default=20, le=100),
    offset: int = Query(default=0),
):
    query = db.query(models.Profile).filter(models.Profile.is_hidden.is_(False))

    if seeking_gender:
        query = query.filter(models.Profile.own_gender == seeking_gender)

    if tags:
        for tag_name in tags:
            query = query.filter(
                models.Profile.tags.any(models.ProfileTag.tag.has(name=tag_name.lower()))
            )

    if keywords:
        for kw in keywords:
            like_pattern = f"%{kw.lower()}%"
            query = query.filter(models.Profile.bio_text.ilike(like_pattern))

    total = query.count()
    profiles = query.offset(offset).limit(limit).all()

    return {
        "total": total,
        "items": [
            {
                "id": p.id,
                "bio_text": p.bio_text,
                "appearance_text": p.appearance_text,
                "tags": [pt.tag.name for pt in p.tags],
            }
            for p in profiles
        ],
    }
