from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app import models, rate_limit, schemas
from app.auth import get_current_user
from app.crud_helpers import escape_like
from app.database import get_db
from app.routers.profiles import require_own_profile

MAX_FILTER_ITEMS = 10
MAX_KEYWORD_LEN = 40

router = APIRouter(prefix="/blog", tags=["blog"])


def _serialize(post: models.BlogPost, author: models.User | None, me: models.User) -> schemas.BlogPostOut:
    profile = author.profile if author else None
    return schemas.BlogPostOut(
        id=post.id,
        author_profile_id=profile.id if (profile and not profile.is_hidden) else None,
        is_mine=post.user_id == me.id,
        content=post.content,
        created_at=post.created_at,
    )


@router.post("", response_model=schemas.BlogPostOut, status_code=status.HTTP_201_CREATED)
def create_post(payload: schemas.BlogPostIn, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    rate_limit.check("blog_post", user.telegram_id, limit=10, window_seconds=3600)
    require_own_profile(user)
    post = models.BlogPost(user_id=user.id, content=payload.content)
    db.add(post)
    db.commit()
    db.refresh(post)
    return _serialize(post, user, user)


@router.get("", response_model=list[schemas.BlogPostOut])
def list_posts(
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = Query(default=30, ge=1, le=100),
    before_id: int | None = Query(default=None, description="Курсор: отдать посты с id меньше этого"),
    tags: list[str] | None = Query(
        default=None, max_length=MAX_FILTER_ITEMS,
        description="Теги АНКЕТЫ автора, а не содержимого поста",
    ),
    keywords: list[str] | None = Query(
        default=None, max_length=MAX_FILTER_ITEMS,
        description="Слова из анкеты автора (о себе / внешность), а не из текста поста",
    ),
):
    """Лента постов. Фильтры намеренно смотрят на АНКЕТУ автора, а не на текст
    поста: цель — знакомства, поэтому фильтруем людей, а не записи.
    Подписок нет сознательно — это не блог-платформа."""
    q = db.query(models.BlogPost)
    if before_id is not None:
        q = q.filter(models.BlogPost.id < before_id)

    if tags or keywords:
        # Отбираем авторов по их анкетам, затем показываем посты только этих людей.
        authors_q = db.query(models.Profile.user_id).filter(models.Profile.is_hidden.is_(False))

        for raw in (tags or []):
            name = " ".join(raw.strip().lower().split())
            if not name:
                continue
            authors_q = authors_q.filter(models.Profile.tags.any(models.ProfileTag.tag.has(name=name)))

        for raw in (keywords or []):
            kw = raw.strip()[:MAX_KEYWORD_LEN]
            if not kw:
                continue
            pattern = f"%{escape_like(kw.lower())}%"
            authors_q = authors_q.filter(
                func.lower(models.Profile.bio_text).like(pattern, escape="\\")
                | func.lower(func.coalesce(models.Profile.appearance_text, "")).like(pattern, escape="\\")
            )

        q = q.filter(models.BlogPost.user_id.in_(authors_q))

    posts = q.order_by(models.BlogPost.id.desc()).limit(limit).all()

    author_ids = {p.user_id for p in posts}
    authors = {
        u.id: u for u in
        db.query(models.User).options(joinedload(models.User.profile)).filter(models.User.id.in_(author_ids)).all()
    } if author_ids else {}
    return [_serialize(p, authors.get(p.user_id), user) for p in posts]


@router.delete("/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_post(post_id: int, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Удалить можно только свой пост."""
    post = db.get(models.BlogPost, post_id)
    if post is None or post.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Пост не найден")
    db.delete(post)
    db.commit()
