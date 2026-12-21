"""Append-only workflow event journal persistence."""

import json
from datetime import datetime
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from engineering_guru.domain.errors import ConflictError, NotFoundError
from engineering_guru.persistence.models import TaskRecord, WorkflowEventRecord, utc_now


def append_event(
    session: Session,
    task_id: str,
    event_type: str,
    payload: dict,
    *,
    actor: str = "system",
    idempotency_key: str | None = None,
    correlation_id: str | None = None,
    from_state: str | None = None,
    to_state: str | None = None,
) -> WorkflowEventRecord:
    """Append one event using a compare-and-swap sequence allocation."""
    if not event_type.strip() or not actor.strip():
        raise ValueError("event_type and actor must not be empty")
    if idempotency_key:
        existing = session.scalar(select(WorkflowEventRecord).where(
            WorkflowEventRecord.task_id == task_id,
            WorkflowEventRecord.idempotency_key == idempotency_key,
        ))
        if existing is not None:
            expected = (event_type, json.dumps(payload, sort_keys=True), from_state, to_state)
            actual = (existing.event_type, existing.payload, existing.from_state, existing.to_state)
            if expected != actual:
                raise ConflictError("Idempotency key was already used for a different event.")
            return existing

    task = session.get(TaskRecord, task_id)
    if task is None:
        raise NotFoundError(f"Task {task_id} was not found.")
    current_sequence = task.event_sequence
    result = session.execute(
        update(TaskRecord)
        .where(TaskRecord.id == task_id, TaskRecord.event_sequence == current_sequence)
        .values(event_sequence=current_sequence + 1)
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("Task journal sequence changed concurrently; reload before retrying.")

    event = WorkflowEventRecord(
        id=str(uuid4()),
        task_id=task_id,
        sequence=current_sequence + 1,
        event_type=event_type,
        from_state=from_state,
        to_state=to_state,
        payload=json.dumps(payload, sort_keys=True, separators=(",", ":")),
        actor=actor,
        idempotency_key=idempotency_key,
        correlation_id=correlation_id,
        created_at=utc_now(),
    )
    session.add(event)
    session.flush()
    return event


def list_events(session: Session, task_id: str, *, after_sequence: int = 0) -> list[WorkflowEventRecord]:
    if session.get(TaskRecord, task_id) is None:
        raise NotFoundError(f"Task {task_id} was not found.")
    return list(session.scalars(
        select(WorkflowEventRecord)
        .where(
            WorkflowEventRecord.task_id == task_id,
            WorkflowEventRecord.sequence > after_sequence,
        )
        .order_by(WorkflowEventRecord.sequence)
    ).all())


def latest_checkpoint(session: Session, task_id: str) -> WorkflowEventRecord | None:
    if session.get(TaskRecord, task_id) is None:
        raise NotFoundError(f"Task {task_id} was not found.")
    return session.scalar(
        select(WorkflowEventRecord)
        .where(
            WorkflowEventRecord.task_id == task_id,
            WorkflowEventRecord.event_type == "checkpoint",
        )
        .order_by(WorkflowEventRecord.sequence.desc())
        .limit(1)
    )
