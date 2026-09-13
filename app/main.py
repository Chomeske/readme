import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models
from app.database import Base, SessionLocal, engine
from app.routers import blog, feed, games, matches, profiles, reports
from app.seed_questions import SEED_QUESTIONS

logging.basicConfig(level=logging.INFO)

Base.metadata.create_all(bind=engine)


def _seed_questions_if_empty() -> None:
    db = SessionLocal()
    try:
        if db.query(models.CompatQuestion).count() == 0:
            for q in SEED_QUESTIONS:
                db.add(models.CompatQuestion(text=q["text"], category=q["category"]))
            db.commit()
    finally:
        db.close()


_seed_questions_if_empty()

app = FastAPI(title="Знакомства без фото — API")

# На проде сузить до домена фронта / Telegram WebApp origin, сейчас открыто для разработки
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(profiles.router)
app.include_router(feed.router)
app.include_router(matches.router)
app.include_router(reports.router)
app.include_router(blog.router)
app.include_router(games.router)


@app.get("/health")
def health():
    return {"status": "ok"}
