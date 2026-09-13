import os

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# На бесплатном контейнерном хостинге (Zeabur) диск эфемерный, поэтому реальные
# данные живут во внешней бесплатной БД — Supabase Postgres. Supabase выдаёт
# connection string вида postgresql://... — SQLAlchemy с этим URL пытается
# использовать драйвер psycopg2 по умолчанию, а у нас psycopg (v3), поэтому
# префикс нормализуем сами, чтобы просто вставить строку из Supabase как есть.
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
if DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

# Supabase-пулер в transaction-режиме (порт 6543) не поддерживает серверные
# prepared statements между разными запросами — без этой настройки periodически
# (не сразу, не на первом запросе — что особенно неприятно ловить в проде)
# всплывает ошибка вида "prepared statement ... does not exist".
if "postgresql+psycopg" in DATABASE_URL:
    connect_args["prepare_threshold"] = None

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
