from datetime import datetime

from pydantic import BaseModel, Field

from app.models import Gender, ReportReason


class ProfileCreate(BaseModel):
    telegram_id: str
    own_gender: Gender
    seeking_gender: Gender
    bio_text: str = Field(min_length=1, max_length=2000)
    appearance_text: str | None = Field(default=None, max_length=1000)
    tags: list[str] = Field(default_factory=list)


class ProfileOut(BaseModel):
    id: int
    own_gender: Gender
    seeking_gender: Gender
    bio_text: str
    appearance_text: str | None
    tags: list[str]
    is_hidden: bool

    class Config:
        from_attributes = True


class CompatAnswerIn(BaseModel):
    question_id: int
    answer_text: str = Field(min_length=1, max_length=1000)


class LikeIn(BaseModel):
    from_telegram_id: str
    to_telegram_id: str


class ConsentShareIn(BaseModel):
    match_id: int
    telegram_id: str  # чьё согласие фиксируем


class ReportIn(BaseModel):
    reporter_telegram_id: str
    target_profile_id: int
    reason: ReportReason


class BlogPostIn(BaseModel):
    telegram_id: str
    content: str = Field(min_length=1, max_length=3000)


class BlogPostOut(BaseModel):
    id: int
    user_id: int
    content: str
    created_at: datetime

    class Config:
        from_attributes = True


class GameStartIn(BaseModel):
    player_telegram_ids: list[str]


class GameMessageIn(BaseModel):
    session_id: str
    telegram_id: str
    message: str
