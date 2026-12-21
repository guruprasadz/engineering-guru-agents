"""Durable workflow journal and recovery tests."""

import pytest
from sqlalchemy import select

from engineering_guru.application.services import create_project, create_task, transition_task
from engineering_guru.domain.errors import ConflictError
from engineering_guru.domain.models import StateTransition, TaskState
from engineering_guru.persistence.database import Base, create_database_engine, create_session_factory
from engineering_guru.persistence.journal import list_events
from engineering_guru.persistence.models import WorkflowEventRecord
from engineering_guru.workflow.orchestrator import WorkflowOrchestrator


@pytest.fixture
def session():
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory() as db:
        yield db
    engine.dispose()


def make_task(session):
    project = create_project(session, "journal-test", "https://github.com/example/repo")
    return create_task(session, project.id, "Implement a small feature")


def test_task_creation_and_transition_are_journaled_atomically(session):
    task = make_task(session)
    orchestrator = WorkflowOrchestrator()
    orchestrator.transition(
        session, task.id, TaskState.DISCOVERY,
        expected_state=TaskState.RECEIVED, expected_version=0,
        reason="Begin discovery", idempotency_key="transition-1",
    )
    events = list_events(session, task.id)
    assert [event.sequence for event in events] == [1, 2]
    assert events[0].event_type == "task_created"
    assert events[1].event_type == "state_transition"
    assert events[1].from_state == "RECEIVED"
    assert events[1].to_state == "DISCOVERY"


def test_checkpoint_can_recover_after_new_orchestrator_instance(session):
    task = make_task(session)
    first = WorkflowOrchestrator()
    sequence = first.record_checkpoint(
        session, task.id,
        current_step="implement",
        completed_steps=["discover", "specify", "plan"],
        next_action="apply approved proposal",
        artifact_refs=[{"sha256": "abc", "kind": "proposal"}],
        workspace_checkpoint={"branch": "ega/task-example", "commit": "deadbeef"},
        verification_status="pending",
    )
    assert sequence == 2

    recovered = WorkflowOrchestrator().recover(session, task.id)
    assert recovered.task.id == task.id
    assert recovered.latest_checkpoint["current_step"] == "implement"
    assert recovered.latest_checkpoint["next_action"] == "apply approved proposal"
    assert recovered.last_event_sequence == 2


def test_idempotent_event_retry_does_not_duplicate(session):
    task = make_task(session)
    orchestrator = WorkflowOrchestrator()
    first = orchestrator.record_event(
        session, task.id, "note", {"message": "waiting"},
        idempotency_key="note-1",
    )
    second = orchestrator.record_event(
        session, task.id, "note", {"message": "waiting"},
        idempotency_key="note-1",
    )
    assert first == second
    assert len(list_events(session, task.id)) == 2


def test_idempotency_key_cannot_be_reused_for_different_event(session):
    task = make_task(session)
    orchestrator = WorkflowOrchestrator()
    orchestrator.record_event(
        session, task.id, "note", {"message": "one"}, idempotency_key="same-key"
    )
    with pytest.raises(ConflictError):
        orchestrator.record_event(
            session, task.id, "note", {"message": "two"}, idempotency_key="same-key"
        )


def test_transition_idempotency_key_replays_same_command(session):
    task = make_task(session)
    command = StateTransition(
        task_id=task.id, from_state=TaskState.RECEIVED,
        to_state=TaskState.DISCOVERY, expected_version=0, reason="Start discovery",
    )
    first = transition_task(session, command, idempotency_key="transition-retry")
    second = transition_task(session, command, idempotency_key="transition-retry")
    assert first.state == second.state == TaskState.DISCOVERY
    assert len(session.scalars(select(WorkflowEventRecord).where(
        WorkflowEventRecord.task_id == task.id
    )).all()) == 2
