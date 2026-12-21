"""Deterministic task orchestration over durable application state."""

import json
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from engineering_guru.application.services import get_task, transition_task
from engineering_guru.domain.models import StateTransition, TaskData, TaskState
from engineering_guru.persistence.journal import append_event, latest_checkpoint, list_events


@dataclass(frozen=True)
class TaskRecoverySnapshot:
    task: TaskData
    latest_checkpoint: dict | None
    last_event_sequence: int
    recent_events: tuple[dict, ...]


class WorkflowOrchestrator:
    """Coordinates durable transitions and checkpoint recording; it does not run agents."""

    def transition(
        self,
        session: Session,
        task_id: str,
        target: TaskState,
        *,
        expected_state: TaskState,
        expected_version: int,
        reason: str,
        actor: str = "orchestrator",
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> TaskData:
        result = transition_task(
            session,
            StateTransition(
                task_id=task_id,
                from_state=expected_state,
                to_state=target,
                expected_version=expected_version,
                reason=reason,
            ),
            actor=actor,
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
        )
        return result

    def record_checkpoint(
        self,
        session: Session,
        task_id: str,
        *,
        current_step: str,
        completed_steps: list[str],
        next_action: str,
        artifact_refs: list[dict] | None = None,
        workspace_checkpoint: dict | None = None,
        verification_status: str = "not_run",
        actor: str = "orchestrator",
        idempotency_key: str | None = None,
    ) -> int:
        if not current_step.strip() or not next_action.strip():
            raise ValueError("current_step and next_action must not be empty")
        event = append_event(
            session,
            task_id,
            "checkpoint",
            {
                "current_step": current_step,
                "completed_steps": completed_steps,
                "next_action": next_action,
                "artifact_refs": artifact_refs or [],
                "workspace_checkpoint": workspace_checkpoint,
                "verification_status": verification_status,
            },
            actor=actor,
            idempotency_key=idempotency_key,
        )
        session.commit()
        return event.sequence

    def record_event(
        self,
        session: Session,
        task_id: str,
        event_type: str,
        payload: dict,
        *,
        actor: str = "orchestrator",
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> int:
        event = append_event(
            session, task_id, event_type, payload, actor=actor,
            idempotency_key=idempotency_key, correlation_id=correlation_id,
        )
        session.commit()
        return event.sequence

    def recover(self, session: Session, task_id: str) -> TaskRecoverySnapshot:
        task = get_task(session, task_id)
        checkpoint = latest_checkpoint(session, task_id)
        events = list_events(session, task_id)
        checkpoint_payload = json.loads(checkpoint.payload) if checkpoint else None
        return TaskRecoverySnapshot(
            task=task,
            latest_checkpoint=checkpoint_payload,
            last_event_sequence=events[-1].sequence if events else 0,
            recent_events=tuple({
                "sequence": event.sequence,
                "event_type": event.event_type,
                "payload": json.loads(event.payload),
                "created_at": event.created_at.isoformat(),
            } for event in events[-20:]),
        )
