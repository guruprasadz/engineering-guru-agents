"""Explicit task state transition rules."""

from engineering_guru.domain.errors import InvalidTransitionError
from engineering_guru.domain.models import TaskState

_ALLOWED: dict[TaskState, set[TaskState]] = {
    TaskState.RECEIVED: {TaskState.DISCOVERY, TaskState.BLOCKED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.DISCOVERY: {TaskState.SPECIFICATION, TaskState.BLOCKED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.SPECIFICATION: {TaskState.PLANNING, TaskState.BLOCKED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.PLANNING: {TaskState.READY, TaskState.BLOCKED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.READY: {TaskState.IMPLEMENTING, TaskState.BLOCKED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.IMPLEMENTING: {TaskState.VERIFYING, TaskState.BLOCKED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.VERIFYING: {TaskState.REVIEWING, TaskState.IMPLEMENTING, TaskState.BLOCKED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.REVIEWING: {TaskState.DELIVERING, TaskState.IMPLEMENTING, TaskState.BLOCKED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.DELIVERING: {TaskState.COMPLETED, TaskState.BLOCKED, TaskState.FAILED, TaskState.CANCELLED},
    TaskState.BLOCKED: {
        TaskState.DISCOVERY, TaskState.SPECIFICATION, TaskState.PLANNING,
        TaskState.READY, TaskState.IMPLEMENTING, TaskState.VERIFYING,
        TaskState.REVIEWING, TaskState.DELIVERING, TaskState.CANCELLED,
    },
    TaskState.FAILED: {TaskState.DISCOVERY},
    TaskState.COMPLETED: set(),
    TaskState.CANCELLED: set(),
}


def validate_transition(current: TaskState, target: TaskState) -> None:
    """Raise when the requested transition is not part of the workflow graph."""
    if target not in _ALLOWED[current]:
        raise InvalidTransitionError(f"Transition {current.value} -> {target.value} is not allowed.")
