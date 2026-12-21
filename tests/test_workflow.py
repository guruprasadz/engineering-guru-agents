from engineering_guru.domain.errors import InvalidTransitionError
from engineering_guru.domain.models import TaskState
from engineering_guru.workflow.transitions import validate_transition


def test_received_can_enter_discovery():
    validate_transition(TaskState.RECEIVED, TaskState.DISCOVERY)


def test_completed_is_terminal():
    try:
        validate_transition(TaskState.COMPLETED, TaskState.DISCOVERY)
    except InvalidTransitionError:
        return
    raise AssertionError("Completed tasks must be terminal.")
