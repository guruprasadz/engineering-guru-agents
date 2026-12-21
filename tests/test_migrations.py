import pytest
from sqlalchemy import inspect, text

from engineering_guru.persistence.database import (
    Base, create_database_engine, initialize_database,
)
from engineering_guru.persistence import models  # noqa: F401


def test_fresh_database_is_created_from_migrations():
    engine = create_database_engine("sqlite://")
    try:
        initialize_database(engine)
        inspector = inspect(engine)
        assert {"projects", "tasks", "state_events", "workflow_events", "alembic_version"} <= set(
            inspector.get_table_names()
        )
        with engine.connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision == "0002_workflow_journal"
    finally:
        engine.dispose()


def test_current_metadata_schema_is_adopted_without_recreation():
    engine = create_database_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        initialize_database(engine)
        with engine.connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision == "0002_workflow_journal"
    finally:
        engine.dispose()


def test_partial_legacy_schema_is_rejected():
    engine = create_database_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE projects (id VARCHAR(36) PRIMARY KEY)")
        with pytest.raises(RuntimeError, match="incomplete application schema"):
            initialize_database(engine)
    finally:
        engine.dispose()



def test_legacy_phase_three_schema_is_upgraded_from_baseline():
    from engineering_guru.persistence.models import (
        ProjectRecord, StateEventRecord, TaskRecord,
    )

    engine = create_database_engine("sqlite://")
    try:
        ProjectRecord.__table__.create(engine)
        TaskRecord.__table__.create(engine)
        StateEventRecord.__table__.create(engine)
        initialize_database(engine)
        inspector = inspect(engine)
        assert "workflow_events" in inspector.get_table_names()
        with engine.connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision == "0002_workflow_journal"
    finally:
        engine.dispose()
