"""Durable end-to-end engineering pipeline executed under a worker lease.

The pipeline deliberately injects model, execution, review, and delivery capabilities.
It owns sequencing and recovery, while adapters retain their existing least-privilege
boundaries. Stage handlers must be idempotent for the supplied idempotency key.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Mapping

from sqlalchemy.orm import sessionmaker

from engineering_guru.application.services import get_task, transition_task
from engineering_guru.domain.models import StateTransition, TaskData, TaskState
from engineering_guru.persistence.journal import append_event, list_events


@dataclass(frozen=True)
class StageContext:
    stage: str
    attempt: int
    idempotency_key: str
    previous_results: Mapping[str, dict]


@dataclass(frozen=True)
class PipelineServices:
    implement: Callable[[TaskData, object, StageContext], dict]
    verify: Callable[[TaskData, object, StageContext], dict]
    review: Callable[[TaskData, object, StageContext], dict]
    deliver: Callable[[TaskData, object, StageContext], dict]
    delivery_authorized: Callable[[TaskData, object], bool]


@dataclass(frozen=True)
class PipelineOutcome:
    task_id: str
    state: TaskState
    completed_stages: tuple[str, ...]
    blocked_reason: str | None = None


class AutonomousEngineeringPipeline:
    """Run implementation through delivery with durable checkpoints and approval gates.

    Discovery/specification/planning remain explicit human- or product-driven phases.
    This pipeline starts only from READY (or a BLOCKED task whose journal proves that
    review was approved and whose delivery approval is now available).
    """

    _STAGES = ("implementation", "verification", "review", "delivery")

    def __init__(
        self,
        session_factory: sessionmaker,
        services: PipelineServices,
        *,
        max_correction_cycles: int = 2,
        actor: str = "engineering-pipeline",
    ) -> None:
        if max_correction_cycles < 0 or max_correction_cycles > 5:
            raise ValueError("max_correction_cycles must be between 0 and 5")
        if not actor.strip() or len(actor) > 120:
            raise ValueError("actor must contain 1 to 120 characters")
        self._sessions = session_factory
        self._services = services
        self._max_corrections = max_correction_cycles
        self._actor = actor

    def _snapshot(self, task_id: str) -> tuple[TaskData, list]:
        with self._sessions() as session:
            task = get_task(session, task_id)
            events = list_events(session, task_id)
        return task, events

    def _transition(self, task: TaskData, target: TaskState, reason: str) -> TaskData:
        with self._sessions() as session:
            return transition_task(
                session,
                StateTransition(
                    task_id=task.id,
                    from_state=task.state,
                    to_state=target,
                    expected_version=task.state_version,
                    reason=reason,
                ),
                actor=self._actor,
                idempotency_key=f"pipeline-transition:{task.id}:{task.state_version}:{target.value}",
            )

    @staticmethod
    def _results(events: list) -> dict[str, dict]:
        results: dict[str, dict] = {}
        for event in events:
            if event.event_type == "pipeline_stage_completed":
                payload = json.loads(event.payload)
                results[payload["stage"]] = payload["result"]
        return results

    def _run_stage(
        self,
        task: TaskData,
        guard: object,
        stage: str,
        callback: Callable[[TaskData, object, StageContext], dict],
        previous: dict[str, dict],
        attempt: int = 1,
    ) -> dict:
        key = f"pipeline:{task.id}:{stage}:{attempt}"
        with self._sessions() as session:
            from engineering_guru.persistence.models import WorkflowEventRecord
            existing = session.query(WorkflowEventRecord).filter_by(
                task_id=task.id, idempotency_key=key,
            ).one_or_none()
            if existing is not None:
                payload = json.loads(existing.payload)
                return payload["result"]

        guard.assert_owned()
        context = StageContext(
            stage=stage, attempt=attempt, idempotency_key=key,
            previous_results=dict(previous),
        )
        result = callback(task, guard, context)
        if not isinstance(result, dict):
            raise TypeError(f"{stage} stage must return a JSON object")
        try:
            encoded = json.dumps(result, sort_keys=True, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{stage} stage result must be JSON serializable") from exc
        if len(encoded.encode("utf-8")) > 24_000:
            raise ValueError(f"{stage} stage result exceeds the 24 KB journal limit")
        guard.assert_owned()
        with self._sessions() as session:
            append_event(
                session, task.id, "pipeline_stage_completed",
                {"stage": stage, "attempt": attempt, "result": result},
                actor=self._actor, idempotency_key=key,
            )
            session.commit()
        return result

    def run(self, task: TaskData, guard: object) -> PipelineOutcome:
        guard.assert_owned()
        current, events = self._snapshot(task.id)
        if current.project_id != task.project_id:
            raise ValueError("Worker task identity does not match the persisted task")
        if current.state == TaskState.COMPLETED:
            return PipelineOutcome(task.id, current.state, self._completed(events))
        previous = self._results(events)
        corrections = sum(
            1 for event in events
            if event.event_type == "pipeline_correction_started"
        )

        if current.state == TaskState.READY:
            current = self._transition(current, TaskState.IMPLEMENTING, "Begin autonomous implementation")
        if current.state == TaskState.IMPLEMENTING:
            if "implementation" not in previous or corrections:
                attempt = corrections + 1
                previous["implementation"] = self._run_stage(
                    current, guard, "implementation", self._services.implement,
                    previous, attempt,
                )
            current = self._transition(current, TaskState.VERIFYING, "Implementation checkpoint recorded")

        if current.state == TaskState.VERIFYING:
            previous = self._results(self._snapshot(task.id)[1])
            verification = self._run_stage(
                current, guard, "verification", self._services.verify, previous,
                corrections + 1,
            )
            if verification.get("passed") is not True:
                if corrections < self._max_corrections:
                    guard.assert_owned()
                    with self._sessions() as session:
                        append_event(
                            session, task.id, "pipeline_correction_started",
                            {"cycle": corrections + 1, "reason": "Verification did not pass"},
                            actor=self._actor,
                            idempotency_key=f"pipeline:{task.id}:correction:{corrections + 1}",
                        )
                        session.commit()
                    current = self._transition(
                        current, TaskState.IMPLEMENTING,
                        "Verification requested a bounded correction",
                    )
                    return PipelineOutcome(task.id, current.state, self._completed(self._snapshot(task.id)[1]))
                current = self._transition(
                    current, TaskState.BLOCKED,
                    "Verification failed after the configured correction limit",
                )
                return PipelineOutcome(
                    task.id, current.state, self._completed(self._snapshot(task.id)[1]),
                    "verification_failed",
                )
            current = self._transition(current, TaskState.REVIEWING, "Verification evidence passed")

        if current.state == TaskState.REVIEWING:
            previous = self._results(self._snapshot(task.id)[1])
            review = self._run_stage(current, guard, "review", self._services.review, previous)
            if review.get("approved") is not True:
                current = self._transition(current, TaskState.BLOCKED, "Independent review did not approve delivery")
                return PipelineOutcome(
                    task.id, current.state, self._completed(self._snapshot(task.id)[1]),
                    "review_not_approved",
                )
            guard.assert_owned()
            with self._sessions() as session:
                append_event(
                    session, task.id, "pipeline_review_approved",
                    {"review": review}, actor=self._actor,
                    idempotency_key=f"pipeline:{task.id}:review-approval",
                )
                session.commit()
            current = self._transition(
                current, TaskState.BLOCKED,
                "Review passed; awaiting a separate delivery approval",
            )
            return PipelineOutcome(
                task.id, current.state, self._completed(self._snapshot(task.id)[1]),
                "awaiting_delivery_approval",
            )

        if current.state == TaskState.BLOCKED:
            events = self._snapshot(task.id)[1]
            review_approved = any(e.event_type == "pipeline_review_approved" for e in events)
            if not review_approved:
                return PipelineOutcome(task.id, current.state, self._completed(events), "approval_or_review_required")
            guard.assert_owned()
            if not self._services.delivery_authorized(current, guard):
                return PipelineOutcome(
                    task.id, current.state, self._completed(events), "awaiting_delivery_approval",
                )
            current = self._transition(current, TaskState.DELIVERING, "Separate delivery approval granted")

        if current.state == TaskState.DELIVERING:
            previous = self._results(self._snapshot(task.id)[1])
            self._run_stage(current, guard, "delivery", self._services.deliver, previous)
            guard.assert_owned()
            current = self._transition(current, TaskState.COMPLETED, "Delivery stage completed")
        return PipelineOutcome(task.id, current.state, self._completed(self._snapshot(task.id)[1]))

    @classmethod
    def _completed(cls, events: list) -> tuple[str, ...]:
        completed = {
            json.loads(event.payload)["stage"]
            for event in events if event.event_type == "pipeline_stage_completed"
        }
        return tuple(stage for stage in cls._STAGES if stage in completed)
