"""Підключення до бази даних SportComplex (SQLAlchemy 2.0)."""
import os

import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.getenv("SPORTCOMPLEX_DB", "sqlite:///./sportcomplex.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(Engine, "connect")
def _sqlite_unicode_lower(dbapi_conn, _record):
    """Вбудована функція SQLite lower() працює лише з ASCII; замінюємо її на
    Python-версію, щоб пошук за ПІБ кирилицею був нечутливим до регістру."""
    if isinstance(dbapi_conn, sqlite3.Connection):
        dbapi_conn.create_function("lower", 1, lambda s: s.lower() if s is not None else None,
                                   deterministic=True)


class Base(DeclarativeBase):
    pass


def get_db():
    """Залежність FastAPI: одна сесія БД на один HTTP-запит."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(bind=None):
    from app import models  # noqa: F401  (реєстрація моделей)

    Base.metadata.create_all(bind=bind or engine)
