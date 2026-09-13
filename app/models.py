import enum
from datetime import datetime

from sqlalchemy import (
    Boolean, Column, DateTime, Enum, ForeignKey, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


class Gender(str, enum.Enum):
    female = "female"
    male = "male"
    other = "other"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    telegram_id = Column(String, unique=True, index=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    profile = relationship("Profile", back_populates="user", uselist=False)


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)

    own_gender = Column(Enum(Gender), nullable=False)
    seeking_gender = Column(Enum(Gender), nullable=False)  # упрощённо; можно расширить до списка

    bio_text = Column(Text, nullable=False, default="")          # "о себе" — свободный текст
    appearance_text = Column(Text, nullable=True)                 # внешность словами, опционально

    is_hidden = Column(Boolean, default=False)  # скрыта после жалобы, до правки автором
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="profile")
    tags = relationship("ProfileTag", back_populates="profile", cascade="all, delete-orphan")
    answers = relationship("CompatAnswer", back_populates="profile", cascade="all, delete-orphan")


class Tag(Base):
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False, index=True)
    category = Column(String, nullable=True)  # например "музыка", "спорт" — для группировки в UI


class ProfileTag(Base):
    __tablename__ = "profile_tags"
    __table_args__ = (UniqueConstraint("profile_id", "tag_id"),)

    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False)
    tag_id = Column(Integer, ForeignKey("tags.id"), nullable=False)

    profile = relationship("Profile", back_populates="tags")
    tag = relationship("Tag")


class CompatQuestion(Base):
    """Вопросы на совместимость — острые, характеризующие, не 'идеальные выходные'."""
    __tablename__ = "compat_questions"

    id = Column(Integer, primary_key=True)
    text = Column(Text, nullable=False)
    category = Column(String, nullable=True)  # зож / эзотерика / агрессия и терпимость / etc.
    active = Column(Boolean, default=True)


class CompatAnswer(Base):
    __tablename__ = "compat_answers"
    __table_args__ = (UniqueConstraint("profile_id", "question_id"),)

    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False)
    question_id = Column(Integer, ForeignKey("compat_questions.id"), nullable=False)
    answer_text = Column(Text, nullable=False)

    profile = relationship("Profile", back_populates="answers")
    question = relationship("CompatQuestion")


class Like(Base):
    __tablename__ = "likes"
    __table_args__ = (UniqueConstraint("from_user_id", "to_user_id"),)

    id = Column(Integer, primary_key=True)
    from_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    to_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("user_a_id", "user_b_id"),)

    id = Column(Integer, primary_key=True)
    user_a_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    user_b_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    # обмен @username требует отдельного явного согласия каждой стороны
    a_consented_username_share = Column(Boolean, default=False)
    b_consented_username_share = Column(Boolean, default=False)


class ReportReason(str, enum.Enum):
    empty_or_stub = "empty_or_stub"          # пустышка / заглушка
    not_about_person = "not_about_person"    # спам / не про человека
    wrong_gender = "wrong_gender"            # похоже, пол указан неверно
    abuse = "abuse"                          # оскорбления / неприемлемый контент


class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True)
    reporter_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_profile_id = Column(Integer, ForeignKey("profiles.id"), nullable=False)
    reason = Column(Enum(ReportReason), nullable=False)
    status = Column(String, default="pending")  # pending / resolved / dismissed
    created_at = Column(DateTime, default=datetime.utcnow)


class BlogPost(Base):
    __tablename__ = "blog_posts"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
