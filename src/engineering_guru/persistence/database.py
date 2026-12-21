"""SQLAlchemy engine and session configuration."""

import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


def database_url() -> str:
    configured = os.environ.get("EGA_DATABASE_URL")
    if configured:
        return configured
    data_dir = Path(os.environ.get("EGA_DATA_DIR", Path.home() / ".engineering-guru"))
    data_dir.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{data_dir / 'engineering-guru.db'}"


def create_database_engine(url: str | None = None) -> Engine:
    resolved_url = url or database_url()
    kwargs = {"pool_pre_ping": True}
    if resolved_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 10}
    engine = create_engine(resolved_url, **kwargs)

    if resolved_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def configure_sqlite(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=10000")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


def create_session_factory(engine: Engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


def initialize_database(engine: Engine) -> None:
    # Import models so their tables are registered on Base.metadata.
    from engineering_guru.persistence import models  # noqa: F401

    Base.metadata.create_all(engine)
