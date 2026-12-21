"""Lease-enforcing decorator for execution-provider side effects."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from engineering_guru.execution.contracts import (
    CommandRequest, CommandResult, EnvironmentHandle, EnvironmentInspection,
    EnvironmentRequest,
)
from engineering_guru.execution.provider import ExecutionProvider
from engineering_guru.persistence.leases import LeaseLostError


class LeaseAwareExecutionProvider:
    """Reject execution mutations unless the worker still owns the task lease.

    Inspection is also guarded because it is commonly used to decide whether
    an environment should be resumed, cancelled, or destroyed.
    """

    def __init__(self, provider: ExecutionProvider, lease_guard) -> None:
        self._provider = provider
        self._lease_guard = lease_guard

    def create_environment(self, request: EnvironmentRequest) -> EnvironmentHandle:
        self._assert_task(request.task_id)
        return self._provider.create_environment(request)

    def inspect_environment(self, handle: EnvironmentHandle) -> EnvironmentInspection:
        self._assert_task(handle.task_id)
        return self._provider.inspect_environment(handle)

    def execute_command(
        self, handle: EnvironmentHandle, request: CommandRequest,
    ) -> CommandResult:
        self._assert_task(handle.task_id)
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="fenced-command")
        future = executor.submit(self._provider.execute_command, handle, request)
        try:
            while True:
                try:
                    result = future.result(timeout=0.25)
                    self._assert_task(handle.task_id)
                    return result
                except FutureTimeout:
                    if future.done():
                        return future.result()
                    if getattr(self._lease_guard, "lost", False):
                        self._provider.cancel_environment(handle)
                        future.cancel()
                        raise LeaseLostError(
                            "Task lease was lost while a command was running; environment cancelled."
                        )
        finally:
            executor.shutdown(wait=not getattr(self._lease_guard, "lost", False), cancel_futures=True)

    def cancel_environment(self, handle: EnvironmentHandle) -> None:
        self._assert_task(handle.task_id)
        self._provider.cancel_environment(handle)

    def destroy_environment(self, handle: EnvironmentHandle) -> None:
        self._assert_task(handle.task_id)
        self._provider.destroy_environment(handle)

    def _assert_task(self, task_id: str) -> None:
        if task_id != self._lease_guard.lease.task_id:
            raise LeaseLostError("Execution handle belongs to a different task lease.")
        self._lease_guard.assert_owned()
