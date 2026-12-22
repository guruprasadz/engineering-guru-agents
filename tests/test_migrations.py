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
        assert {"projects", "tasks", "state_events", "workflow_events", "policy_approvals", "policy_decisions", "task_leases", "repository_profiles", "alembic_version"} <= set(
            inspector.get_table_names()
        )
        with engine.connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision == "0005_repository_profiles"
    finally:
        engine.dispose()


def test_current_metadata_schema_is_adopted_without_recreation():
    engine = create_database_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        initialize_database(engine)
        with engine.connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision == "0005_repository_profiles"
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
    engine = create_database_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE projects (id VARCHAR(36) PRIMARY KEY, name VARCHAR(120) NOT NULL, "
                "repository_url VARCHAR(2048) NOT NULL, created_at DATETIME NOT NULL)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE tasks (id VARCHAR(36) PRIMARY KEY, project_id VARCHAR(36) NOT NULL, "
                "objective TEXT NOT NULL, state VARCHAR(24) NOT NULL, state_version INTEGER NOT NULL, "
                "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
                "FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE RESTRICT)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE state_events (id VARCHAR(36) PRIMARY KEY, task_id VARCHAR(36) NOT NULL, "
                "from_state VARCHAR(24) NOT NULL, to_state VARCHAR(24) NOT NULL, "
                "from_version INTEGER NOT NULL, to_version INTEGER NOT NULL, reason VARCHAR(2000) NOT NULL, "
                "created_at DATETIME NOT NULL, "
                "FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE RESTRICT)"
            )
        initialize_database(engine)
        inspector = inspect(engine)
        assert "workflow_events" in inspector.get_table_names()
        assert "event_sequence" in {
            column["name"] for column in inspector.get_columns("tasks")
        }
        with engine.connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision == "0005_repository_profiles"
    finally:
        engine.dispose()



def test_unversioned_phase_fifteen_schema_applies_new_lease_migration():
    engine = create_database_engine("sqlite://")
    try:
        initialize_database(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql("DROP TABLE repository_profiles")
            connection.exec_driver_sql("DROP TABLE task_leases")
            connection.exec_driver_sql("DROP TABLE alembic_version")
        initialize_database(engine)
        inspector = inspect(engine)
        assert "task_leases" in inspector.get_table_names()
        with engine.connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision == "0005_repository_profiles"
    finally:
        engine.dispose()


def test_unversioned_phase_eleven_schema_applies_later_migrations():
    engine = create_database_engine("sqlite://")
    try:
        initialize_database(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql("DROP TABLE repository_profiles")
            connection.exec_driver_sql("DROP TABLE task_leases")
            connection.exec_driver_sql("DROP TABLE policy_decisions")
            connection.exec_driver_sql("DROP TABLE policy_approvals")
            connection.exec_driver_sql("DROP TABLE alembic_version")
        initialize_database(engine)
        inspector = inspect(engine)
        assert {"policy_approvals", "policy_decisions", "task_leases"} <= set(
            inspector.get_table_names()
        )
        with engine.connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert revision == "0005_repository_profiles"
    finally:
        engine.dispose()
