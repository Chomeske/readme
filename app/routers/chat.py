"""
Личные сообщения и комментарии к абзацам анкеты.

Как устроено хранение (важно понимать, прежде чем читать код):

  Сервер НЕ хранит переписку. Он работает как почтовый ящик: принимает
  сообщение, держит его до тех пор, пока адресат не заберёт, и сразу после
  выдачи удаляет. Историю переписки хранят сами клиенты у себя локально.

  Что это даёт: база почти не растёт, переписка не лежит на чужом сервере.
  Чем платим (честно): история живёт ровно на том устройстве, где её забрали.
  Очистил данные приложения — история пропала, восстановить неоткуда.

  Недоставленные сообщения удаляются по TTL, чтобы письма в никуда не копились.

Беседа (Thread) при этом остаётся: она весит несколько байт и нужна, чтобы
клиент понимал, к какому человеку относится локальная история.
Матч для переписки НЕ требуется — он нужен только для обмена @username.
"""

from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import models, notify, rate_limit, schemas
from app.auth import get_current_user
from app.database import get_db
from app.models import utcnow

router = APIRouter(prefix="/chat", tags=["chat"])

UNDELIVERED_TTL_DAYS = 30


def _pair(a_id: int, b_id: int) -> tuple[int, int]:
    return (a_id, b_id) if a_id < b_id else (b_id, a_id)


def _get_or_create_thread(db: Session, user_a: models.User, user_b: models.User) -> models.Thread:
    a_id, b_id = _pair(user_a.id, user_b.id)
    thread = db.query(models.Thread).filter_by(user_a_id=a_id, user_b_id=b_id).first()
    if thread is None:
        thread = models.Thread(user_a_id=a_id, user_b_id=b_id)
        db.add(thread)
        db.commit()
        db.refresh(thread)
    return thread


def _profile_id_of(db: Session, user_id: int) -> int | None:
    profile = db.query(models.Profile).filter_by(user_id=user_id).first()
    return profile.id if profile else None


def _purge_expired(db: Session) -> None:
    """Чистим письма, которые так и не забрали. Вызывается при отправке —
    отдельного планировщика на бесплатном тарифе нет и не нужно."""
    cutoff = utcnow() - timedelta(days=UNDELIVERED_TTL_DAYS)
    db.query(models.Message).filter(models.Message.created_at < cutoff).delete(synchronize_session=False)
    db.commit()


@router.post("/messages", status_code=status.HTTP_201_CREATED)
def send_message(
    payload: schemas.MessageIn,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    rate_limit.check("chat_send", user.telegram_id, limit=60, window_seconds=3600)

    target_profile = db.get(models.Profile, payload.to_profile_id)
    if target_profile is None or target_profile.is_hidden:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Анкета не найдена")
    recipient = db.get(models.User, target_profile.user_id)
    if recipient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Анкета не найдена")
    if recipient.id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Нельзя написать самому себе")

    thread = _get_or_create_thread(db, user, recipient)
    thread.last_message_at = utcnow()

    message = models.Message(
        thread_id=thread.id,
        sender_user_id=user.id,
        recipient_user_id=recipient.id,
        body=payload.body,
        anchor=payload.anchor,
        quote=payload.quote,
    )
    db.add(message)
    db.commit()

    _purge_expired(db)

    background.add_task(notify.notify_new_message, recipient.telegram_id, is_comment=bool(payload.anchor))

    return {"thread_id": thread.id, "delivered_to_server": True}


@router.get("/inbox", response_model=list[schemas.MessageOut])
def fetch_inbox(
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    """Забирает все новые сообщения ОДИН раз и удаляет их с сервера.

    Клиент обязан сохранить их локально: повторно они не придут.
    Так и работает «локальное хранение чатов» — сервер остаётся транзитом."""
    messages = (
        db.query(models.Message)
        .filter(models.Message.recipient_user_id == user.id)
        .order_by(models.Message.created_at.asc())
        .limit(500)
        .all()
    )

    out = [
        schemas.MessageOut(
            id=m.id,
            thread_id=m.thread_id,
            from_profile_id=_profile_id_of(db, m.sender_user_id),
            body=m.body,
            anchor=m.anchor,
            quote=m.quote,
            created_at=m.created_at,
        )
        for m in messages
    ]

    if messages:
        ids = [m.id for m in messages]
        db.query(models.Message).filter(models.Message.id.in_(ids)).delete(synchronize_session=False)
        db.commit()

    return out


@router.get("/threads", response_model=list[schemas.ThreadOut])
def list_threads(
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    """Список бесед. Сообщений тут нет — они у клиента. Здесь же видно
    состояние обмена контактами, потому что согласие даётся внутри беседы."""
    threads = (
        db.query(models.Thread)
        .filter(or_(models.Thread.user_a_id == user.id, models.Thread.user_b_id == user.id))
        .order_by(models.Thread.last_message_at.desc())
        .all()
    )

    result: list[schemas.ThreadOut] = []
    for thread in threads:
        other_id = thread.user_b_id if thread.user_a_id == user.id else thread.user_a_id

        a_id, b_id = _pair(user.id, other_id)
        match = db.query(models.Match).filter_by(user_a_id=a_id, user_b_id=b_id).first()

        i_consented = both = False
        other_username = None
        if match:
            i_am_a = match.user_a_id == user.id
            i_consented = match.a_consented_username_share if i_am_a else match.b_consented_username_share
            both = match.a_consented_username_share and match.b_consented_username_share
            if both:
                other = db.get(models.User, other_id)
                other_username = other.username if other else None

        result.append(schemas.ThreadOut(
            thread_id=thread.id,
            other_profile_id=_profile_id_of(db, other_id),
            last_message_at=thread.last_message_at,
            match_id=match.id if match else None,
            i_consented=i_consented,
            both_consented=both,
            other_username=other_username,
        ))

    return result
