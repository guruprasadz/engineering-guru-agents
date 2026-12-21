"""Provider boundary consumed by orchestration and application services."""

from typing import Protocol

from engineering_guru.execution.contracts import (
    CommandRequest,
    CommandResult,
    EnvironmentHandle,
    EnvironmentInspection,
    EnvironmentRequest,
)


class ExecutionProvider(Protocol):
    """Runs commands in isolated, task-scoped environments.

    The provider does not own task state, Git workflow, context, credentials,
    or artifact retention. Those remain control-plane responsibilities.
    """

    def create_environment(self, request: EnvironmentRequest) -> EnvironmentHandle: ...

    def inspect_environment(self, handle: EnvironmentHandle) -> EnvironmentInspection: ...

    def execute_command(
        self, handle: EnvironmentHandle, request: CommandRequest
    ) -> CommandResult: ...

    def cancel_environment(self, handle: EnvironmentHandle) -> None: ...

    def destroy_environment(self, handle: EnvironmentHandle) -> None: ...
