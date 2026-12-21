"""SQLAlchemy engine, session, and schema migration configuration."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, inspect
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
    """Upgrade the database to the latest schema revision.

    Databases created by the initial Phase 3 release used metadata.create_all().
    A complete copy of that initial schema is safely adopted by stamping the
    baseline revision. A partially initialized schema is rejected for manual
    inspection rather than being modified implicitly.
    """
    from engineering_guru.persistence import models  # noqa: F401

    repository_root = Path(__file__).resolve().parents[3]
    config = Config(str(repository_root / "alembic.ini"))
    config.set_main_option("script_location", str(repository_root / "migrations"))

    required_tables = {"projects", "tasks", "state_events"}
    # Keep the migration and its version-table update inside one committed
    # transaction. Closing a plain engine.connect() connection would roll back
    # SQLite autobegin transactions, leaving alembic_version empty.
    with engine.begin() as connection:
        existing_tables = set(inspect(connection).get_table_names())
        application_tables = existing_tables & required_tables
        if application_tables and application_tables != required_tables:
            missing = sorted(required_tables - application_tables)
            raise RuntimeError(
                "Database contains an incomplete application schema; "
                f"missing tables: {', '.join(missing)}. Back up and inspect the database "
                "before applying migrations."
            )

        config.attributes["connection"] = connection
        if application_tables == required_tables and "alembic_version" not in existing_tables:
            task_columns = {column["name"] for column in inspect(connection).get_columns("tasks")}
            has_journal = "workflow_events" in existing_tables and "event_sequence" in task_columns
            if has_journal:
                # A schema created from current ORM metadata already contains all current tables.
                command.stamp(config, "head")
            else:
                # Adopt the original Phase 3 schema at its actual baseline, then apply every
                # subsequent migration. Stamping directly to head would skip new tables.
                command.stamp(config, "0001_initial_schema")
                command.upgrade(config, "head")
        else:
            command.upgrade(config, "head")
