"""
Схемы запросов/ответов.

ВАЖНО: ни в одной входной схеме больше нет telegram_id. Личность запроса
берётся из проверенной подписи Telegram (app/auth.py), а не из тела.
"""

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import Gender, ReportReason, ReportStatus

# Тег: буквы/цифры любых алфавитов, пробел, дефис, подчёркивание. 1–40 символов.
_TAG_RE = re.compile(r"^[\w\- ]{1,40}$", re.UNICODE)
MAX_TAGS = 30

# Длина анкеты. Минимум — чтобы «привет, пиши» не считалось анкетой в
# приложении, где анкету читают. Проверяется ПОСЛЕ очистки текста,
# иначе 300 пробелов прошли бы за валидную анкету.
MIN_BIO_CHARS = 300
MAX_BIO_CHARS = 10_000
MAX_APPEARANCE_CHARS = 2_000
MAX_ANSWER_CHARS = 2_000
MAX_MESSAGE_CHARS = 4_000
MAX_QUOTE_CHARS = 280

MAX_NAME_CHARS = 80
MAX_CITY_CHARS = 80
MIN_AGE = 18
MAX_AGE = 99


def _clean_text(value: str) -> str:
    # Убираем управляющие символы (кроме перевода строки/таба) — защита от
    # мусора вроде \x00, который ломает Postgres, и от невидимых символов в UI.
    return "".join(ch for ch in value if ch in "\n\t" or (ch.isprintable())).strip()


class ProfileIn(BaseModel):
    own_gender: Gender
    seeking_gender: Gender | None = None  # подсказка для ленты по умолчанию; можно не указывать
    name: str | None = Field(default=None, max_length=MAX_NAME_CHARS)
    city: str | None = Field(default=None, max_length=MAX_CITY_CHARS)
    age: int | None = Field(default=None, ge=MIN_AGE, le=MAX_AGE)
    bio_text: str = Field(min_length=1, max_length=MAX_BIO_CHARS)
    appearance_text: str | None = Field(default=None, max_length=MAX_APPEARANCE_CHARS)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS)

    @field_validator("bio_text", "appearance_text", "name", "city")
    @classmethod
    def _strip_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = _clean_text(v)
        return v or None

    @field_validator("bio_text")
    @classmethod
    def _bio_long_enough(cls, v: str | None) -> str:
        if not v:
            raise ValueError("bio_text не может быть пустым")
        if len(v) < MIN_BIO_CHARS:
            raise ValueError(
                f"в анкете должно быть не меньше {MIN_BIO_CHARS} символов, сейчас {len(v)}"
            )
        return v

    @field_validator("tags")
    @classmethod
    def _normalize_tags(cls, tags: list[str]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for raw in tags:
            name = " ".join(raw.strip().lower().split())
            if not name:
                continue
            if not _TAG_RE.match(name):
                raise ValueError(f"недопустимый тег: {raw!r} (1–40 символов: буквы, цифры, пробел, дефис)")
            if name not in seen:
                seen.add(name)
                result.append(name)
        return result


class ProfileOut(BaseModel):
    """Своя анкета — видна владельцу полностью, включая is_hidden."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    own_gender: Gender
    seeking_gender: Gender | None
    name: str | None
    city: str | None
    age: int | None
    bio_text: str
    appearance_text: str | None
    tags: list[str]
    is_hidden: bool


class ProfilePublicOut(BaseModel):
    """Чужая анкета — без служебных полей."""
    id: int
    own_gender: Gender
    name: str | None
    city: str | None
    age: int | None
    bio_text: str
    appearance_text: str | None
    tags: list[str]
    answers: list["CompatAnswerOut"]


class CompatAnswerIn(BaseModel):
    question_id: int
    answer_text: str = Field(min_length=1, max_length=MAX_ANSWER_CHARS)

    @field_validator("answer_text")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = _clean_text(v)
        if not v:
            raise ValueError("answer_text не может быть пустым")
        return v


class CompatAnswerOut(BaseModel):
    question_id: int
    question_text: str
    answer_text: str


class LikeIn(BaseModel):
    target_profile_id: int  # лайкаем АНКЕТУ (её id публичен), а не telegram_id


class LikeOut(BaseModel):
    matched: bool
    match_id: int | None = None


class ConsentShareIn(BaseModel):
    match_id: int


class MatchOut(BaseModel):
    match_id: int
    other_profile_id: int | None
    i_consented: bool
    both_consented: bool
    # Заполняется ТОЛЬКО когда both_consented — иначе всегда null
    other_username: str | None = None


class ReportIn(BaseModel):
    target_profile_id: int
    reason: ReportReason


class ReportOut(BaseModel):
    id: int
    target_profile_id: int
    reason: ReportReason
    status: ReportStatus
    created_at: datetime
    reports_on_same_profile: int


class BlogPostIn(BaseModel):
    content: str = Field(min_length=1, max_length=5_000)

    @field_validator("content")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = _clean_text(v)
        if not v:
            raise ValueError("content не может быть пустым")
        return v


class BlogPostOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    # Наружу — id АНКЕТЫ автора (публичный), а не внутренний user_id
    author_profile_id: int | None
    is_mine: bool
    content: str
    created_at: datetime


class GameStartIn(BaseModel):
    # Второй игрок — по id анкеты; сам инициатор берётся из подписи.
    # Играть можно только с теми, с кем есть матч (иначе это канал для спама).
    opponent_profile_id: int


class GameMessageIn(BaseModel):
    session_id: str = Field(min_length=36, max_length=36)  # uuid4
    message: str = Field(min_length=1, max_length=1000)

    @field_validator("message")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = _clean_text(v)
        if not v:
            raise ValueError("message не может быть пустым")
        return v


class GameStateOut(BaseModel):
    session_id: str
    game_id: str
    finished: bool
    my_turn: bool
    # Публичный лог реплик игры для обоих игроков (без секретов)
    log: list[str]
    meta: dict


# ---------- Личные сообщения и комментарии ----------

class MessageIn(BaseModel):
    """Отправка сообщения. Адресат — по id анкеты: чужой telegram_id клиенту не нужен.

    Если задан anchor, это комментарий к конкретному блоку анкеты — он попадает
    в ту же беседу, что и обычные сообщения, а не живёт отдельной веткой.
    Картинок нет намеренно: поле только текстовое."""
    to_profile_id: int
    body: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    anchor: str | None = Field(default=None, max_length=64)
    quote: str | None = Field(default=None, max_length=MAX_QUOTE_CHARS)

    @field_validator("body", "quote")
    @classmethod
    def _strip_message(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _clean_text(v) or None

    @field_validator("body")
    @classmethod
    def _body_not_empty(cls, v: str | None) -> str:
        if not v:
            raise ValueError("сообщение не может быть пустым")
        return v

    @field_validator("anchor")
    @classmethod
    def _anchor_known(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v in ("bio", "appearance"):
            return v
        if v.startswith("answer:") and v[7:].isdigit():
            return v
        raise ValueError("неизвестный anchor")


class MessageOut(BaseModel):
    """Сообщение, выдаваемое получателю ровно один раз: после выдачи запись
    на сервере удаляется, дальше историю хранит клиент."""
    id: int
    thread_id: int
    from_profile_id: int | None
    body: str
    anchor: str | None
    quote: str | None
    created_at: datetime


class ThreadOut(BaseModel):
    thread_id: int
    other_profile_id: int | None
    last_message_at: datetime
    # Обмен контактами живёт внутри беседы: тут же видно, есть ли матч,
    # согласилась ли я, согласились ли оба и какой в итоге @username.
    match_id: int | None = None
    i_consented: bool = False
    both_consented: bool = False
    other_username: str | None = None
