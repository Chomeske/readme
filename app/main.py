import logging
import uuid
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
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=600,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"  # ответы с личными данными не кэшируем
    return response


def _error_response(status_code: int, request: Request, exc: Exception, *, public_detail: str) -> JSONResponse:
    # error_id — чтобы можно было найти конкретный сбой в логах по жалобе
    # пользователя, не раскрывая внутренности (текст SQL, трейсбек) наружу.
    error_id = uuid.uuid4().hex[:12]
    logger.exception("[%s] %s on %s %s: %r", error_id, exc.__class__.__name__, request.method, request.url.path, exc)
    return JSONResponse(
        status_code=status_code,
        content={"detail": f"{public_detail} (код {error_id})", "error_id": error_id},
    )


@app.exception_handler(SQLAlchemyError)
async def _db_error_handler(request: Request, exc: SQLAlchemyError):
    # Не отдаём наружу текст SQL-ошибок (имена таблиц, значения) — только в лог
    return _error_response(500, request, exc, public_detail="Внутренняя ошибка базы данных")


@app.exception_handler(Exception)
async def _unhandled_error_handler(request: Request, exc: Exception):
    """Ловит ВСЁ, что не поймано выше (Redis, баги в коде, что угодно).

    КРИТИЧНО для CORS: если исключение не поймано ни одним обработчиком,
    его ловит Starlette'овский ServerErrorMiddleware, который стоит СНАРУЖИ
    от CORSMiddleware — и отдаёт 500 БЕЗ заголовков Access-Control-Allow-*.
    Браузер в этом случае не показывает fetch() реальный статус/тело ответа,
    а просто роняет запрос с сетевой ошибкой — на фронте это выглядит
    неотличимо от обрыва соединения, хотя сервер на самом деле ответил.
    Регистрация обработчика для голого Exception здесь гарантирует, что
    ответ пройдёт через CORSMiddleware как обычно, и фронт увидит настоящий
    код ошибки вместо заглушки "проверь соединение".
    """
    return _error_response(500, request, exc, public_detail="Внутренняя ошибка сервера")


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
