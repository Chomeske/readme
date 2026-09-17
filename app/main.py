import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app import config, models
from app.database import Base, SessionLocal, engine
from app.routers import blog, chat, feed, games, matches, profiles, reports
from app.seed_questions import SEED_QUESTIONS

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("main")


def _seed_questions_if_empty() -> None:
    db = SessionLocal()
    try:
        if db.query(models.CompatQuestion).count() == 0:
            for q in SEED_QUESTIONS:
                db.add(models.CompatQuestion(text=q["text"], category=q["category"]))
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.validate_startup()
    Base.metadata.create_all(bind=engine)
    _seed_questions_if_empty()
    yield


app = FastAPI(
    title="Знакомства без фото — API",
    lifespan=lifespan,
    # В проде документация скрыта: это карта всех эндпоинтов для атакующего
    docs_url=None if config.DISABLE_DOCS else "/docs",
    redoc_url=None,
    openapi_url=None if config.DISABLE_DOCS else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "X-Telegram-Init-Data", "Content-Type", "X-Dev-Telegram-Id"],
    max_age=600,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"  # ответы с личными данными не кэшируем
    return response


@app.exception_handler(SQLAlchemyError)
async def _db_error_handler(request: Request, exc: SQLAlchemyError):
    # Не отдаём наружу текст SQL-ошибок (имена таблиц, значения) — только в лог
    logger.exception("DB error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Внутренняя ошибка"})


app.include_router(profiles.router)
app.include_router(feed.router)
app.include_router(matches.router)
app.include_router(reports.router)
app.include_router(blog.router)
app.include_router(games.router)
app.include_router(chat.router)


@app.get("/health")
def health():
    return {"status": "ok"}
