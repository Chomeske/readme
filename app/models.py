import enum
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, DateTime, Enum, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Gender(str, enum.Enum):
    """Ровно два значения — по требованию продукта. Третьего варианта нет намеренно."""
    female = "female"
    male = "male"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    # Только цифры, приходит ТОЛЬКО из проверенного initData (см. app/auth.py)
    telegram_id = Column(String(32), unique=True, index=True, nullable=False)
    # @username из initData — нужен для обмена контактами после взаимного согласия.
    # Хранится, но никогда не отдаётся наружу до both_consented.
    username = Column(String(64), nullable=True)
    is_banned = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    profile = relationship("Profile", back_populates="user", uselist=False)


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)

    own_gender = Column(Enum(Gender), nullable=False)
    # Кого автор(ка) анкеты хочет видеть в ответ. По умолчанию (mutual_interest=True
    # в /feed) те, кому анкета не подходит по этому полю, её вообще не увидят —
    # то есть это не просто подсказка фронту, а настоящий фильтр видимости.
    # None означает "кого угодно" — тогда анкета видна всем.
    seeking_gender = Column(Enum(Gender), nullable=True)

    # Имя, город, возраст — по запросу продукта. Все три необязательные:
    # это анкета "без фото", и часть смысла приложения в том, что человека
    # сначала читают, а не оценивают по паспортным данным — так что закрывать
    # анкету без имени/города/возраста NOT nullable было бы решением ЗА автора.
    name = Column(String(80), nullable=True)
    city = Column(String(80), nullable=True)
    age = Column(Integer, nullable=True)

    bio_text = Column(Text, nullable=False, default="")          # "о себе" — свободный текст
    appearance_text = Column(Text, nullable=True)                 # внешность словами, опционально

    is_hidden = Column(Boolean, default=False, nullable=False)  # скрыта после жалобы, до правки автором
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="profile")
    tags = relationship("ProfileTag", back_populates="profile", cascade="all, delete-orphan")
    answers = relationship("CompatAnswer", back_populates="profile", cascade="all, delete-orphan")


class Tag(Base):
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True)
    name = Column(String(40), unique=True, nullable=False, index=True)
    category = Column(String(40), nullable=True)  # например "музыка", "спорт" — для группировки в UI


class ProfileTag(Base):
    __tablename__ = "profile_tags"
    __table_args__ = (UniqueConstraint("profile_id", "tag_id"),)

    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    tag_id = Column(Integer, ForeignKey("tags.id"), nullable=False, index=True)

    profile = relationship("Profile", back_populates="tags")
    tag = relationship("Tag")


class CompatQuestion(Base):
    """Вопросы на совместимость — острые, характеризующие, не 'идеальные выходные'."""
    __tablename__ = "compat_questions"

    id = Column(Integer, primary_key=True)
    text = Column(Text, nullable=False)
    category = Column(String(40), nullable=True)
    active = Column(Boolean, default=True, nullable=False)


class CompatAnswer(Base):
    __tablename__ = "compat_answers"
    __table_args__ = (UniqueConstraint("profile_id", "question_id"),)

    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("compat_questions.id"), nullable=False)
    answer_text = Column(Text, nullable=False)

    profile = relationship("Profile", back_populates="answers")
    question = relationship("CompatQuestion")


class Like(Base):
    __tablename__ = "likes"
    __table_args__ = (
        UniqueConstraint("from_user_id", "to_user_id"),
        Index("ix_likes_to_from", "to_user_id", "from_user_id"),
    )

    id = Column(Integer, primary_key=True)
    from_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    to_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("user_a_id", "user_b_id"),)

    id = Column(Integer, primary_key=True)
    # user_a_id < user_b_id всегда — так пара уникальна независимо от порядка лайков
    user_a_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    user_b_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    # обмен @username требует отдельного явного согласия каждой стороны
    a_consented_username_share = Column(Boolean, default=False, nullable=False)
    b_consented_username_share = Column(Boolean, default=False, nullable=False)


class Thread(Base):
    """Беседа двух людей. Живёт долго и весит копейки: сами сообщения тут не хранятся.

    Беседа заводится либо прямым сообщением, либо комментарием к абзацу анкеты —
    поэтому для переписки матч не нужен. Матч нужен только для обмена @username."""
    __tablename__ = "threads"
    __table_args__ = (UniqueConstraint("user_a_id", "user_b_id"),)

    id = Column(Integer, primary_key=True)
    # тот же приём, что и в matches: user_a_id < user_b_id, пара уникальна
    user_a_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user_b_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    last_message_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class Message(Base):
    """ТРАНЗИТНОЕ хранилище: сообщение лежит на сервере только до того момента,
    как получатель его заберёт. После выдачи запись удаляется — историю
    переписки хранят клиенты у себя локально.

    Недоставленные сообщения подчищаются по TTL (см. UNDELIVERED_TTL_DAYS),
    чтобы бесплатная база не забивалась письмами в никуда."""
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True)
    thread_id = Column(Integer, ForeignKey("threads.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    recipient_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    body = Column(Text, nullable=False)  # только текст: картинок в этом приложении нет

    # Комментарий к абзацу = обычное сообщение с якорем. Так комментирование
    # автоматически превращается в беседу, а не в отдельную ветку-сироту.
    anchor = Column(String(64), nullable=True)   # "bio" | "appearance" | "answer:<id>"
    quote = Column(String(280), nullable=True)   # процитированный фрагмент

    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class ReportReason(str, enum.Enum):
    empty_or_stub = "empty_or_stub"          # пустышка / заглушка
    not_about_person = "not_about_person"    # спам / не про человека
    wrong_gender = "wrong_gender"            # похоже, пол указан неверно
    abuse = "abuse"                          # оскорбления / неприемлемый контент


class ReportStatus(str, enum.Enum):
    pending = "pending"
    resolved = "resolved"
    dismissed = "dismissed"


class Report(Base):
    __tablename__ = "reports"
    # Одна жалоба от одного человека на одну анкету — иначе флуд жалобами
    __table_args__ = (UniqueConstraint("reporter_user_id", "target_profile_id"),)

    id = Column(Integer, primary_key=True)
    reporter_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False, index=True)
    reason = Column(Enum(ReportReason), nullable=False)
    status = Column(Enum(ReportStatus), default=ReportStatus.pending, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class BlogPost(Base):
    __tablename__ = "blog_posts"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
