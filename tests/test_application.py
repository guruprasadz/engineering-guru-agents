import pytest
from sqlalchemy import select

from engineering_guru.application.services import (
    create_project, create_task, get_task, transition_task,
)
from engineering_guru.domain.errors import ConflictError, InvalidTransitionError, NotFoundError
from engineering_guru.domain.models import StateTransition, TaskState
from engineering_guru.persistence.database import (
    Base, create_database_engine, create_session_factory,
)
from engineering_guru.persistence.models import StateEventRecord


@pytest.fixture
def session():
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory() as db:
        yield db
    engine.dispose()


def test_project_task_vertical_slice(session):
    project = create_project(session, "sample", "https://github.com/example/sample")
    task = create_task(session, project.id, "Add a health endpoint")

    assert task.project_id == project.id
    assert task.state == TaskState.RECEIVED
    assert task.state_version == 0
    assert get_task(session, task.id).objective == "Add a health endpoint"
    events = session.scalars(
        select(StateEventRecord).where(StateEventRecord.task_id == task.id)
    ).all()
    assert len(events) == 1
    assert events[0].to_state == TaskState.RECEIVED.value


def test_transition_is_persisted_with_version_increment(session):
    project = create_project(session, "sample", "https://github.com/example/sample")
    task = create_task(session, project.id, "Add a health endpoint")
    updated = transition_task(session, StateTransition(
        task_id=task.id, from_state=TaskState.RECEIVED,
        to_state=TaskState.DISCOVERY, expected_version=0, reason="Begin repository discovery",
    ))
    assert updated.state == TaskState.DISCOVERY
    assert updated.state_version == 1
    events = session.scalars(
        select(StateEventRecord).where(StateEventRecord.task_id == task.id)
    ).all()
    assert len(events) == 2
    assert events[-1].from_version == 0
    assert events[-1].to_version == 1


def test_stale_version_is_rejected(session):
    project = create_project(session, "sample", "https://github.com/example/sample")
    task = create_task(session, project.id, "Add a health endpoint")
    transition_task(session, StateTransition(
        task_id=task.id, from_state=TaskState.RECEIVED,
        to_state=TaskState.DISCOVERY, expected_version=0, reason="Start",
    ))
    with pytest.raises(ConflictError):
        transition_task(session, StateTransition(
            task_id=task.id, from_state=TaskState.RECEIVED,
            to_state=TaskState.DISCOVERY, expected_version=0, reason="Stale retry",
        ))


def test_invalid_transition_is_rejected(session):
    project = create_project(session, "sample", "https://github.com/example/sample")
    task = create_task(session, project.id, "Add a health endpoint")
    with pytest.raises(InvalidTransitionError):
        transition_task(session, StateTransition(
            task_id=task.id, from_state=TaskState.RECEIVED,
            to_state=TaskState.COMPLETED, expected_version=0, reason="Skip workflow",
        ))


def test_missing_project_is_rejected(session):
    with pytest.raises(NotFoundError):
        create_task(session, "missing", "Do something")
