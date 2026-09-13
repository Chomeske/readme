from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud_helpers import get_or_create_user
from app.database import get_db

router = APIRouter(prefix="/blog", tags=["blog"])


@router.post("", response_model=schemas.BlogPostOut)
def create_post(payload: schemas.BlogPostIn, db: Session = Depends(get_db)):
    user = get_or_create_user(db, payload.telegram_id)
    post = models.BlogPost(user_id=user.id, content=payload.content)
    db.add(post)
    db.commit()
    db.refresh(post)
    return post


@router.get("", response_model=list[schemas.BlogPostOut])
def list_posts(db: Session = Depends(get_db), limit: int = Query(default=30, le=100)):
    return (
        db.query(models.BlogPost)
        .order_by(models.BlogPost.created_at.desc())
        .limit(limit)
        .all()
    )
