import pytest

from engineering_guru.execution.contracts import (
    CommandRequest, CommandResult, EnvironmentHandle, EnvironmentInspection,
    EnvironmentRequest,
)
from engineering_guru.execution.fenced import LeaseAwareExecutionProvider
from engineering_guru.persistence.leases import LeaseLostError


class FakeGuard:
    def __init__(self, task_id):
        from types import SimpleNamespace
        self.lease = SimpleNamespace(task_id=task_id)
        self.valid = True
        self.lost = False
    def assert_owned(self):
        if not self.valid:
            self.lost = True
            raise LeaseLostError("expired")


class FakeProvider:
    def __init__(self):
        self.calls = []
    def create_environment(self, request):
        self.calls.append("create")
        return EnvironmentHandle(environment_id="a" * 64, task_id=request.task_id, image=request.image)
    def inspect_environment(self, handle):
        self.calls.append("inspect")
        return EnvironmentInspection(environment_id=handle.environment_id, status="RUNNING")
    def execute_command(self, handle, request):
        self.calls.append("execute")
        return CommandResult(argv=request.argv, exit_code=0, stdout="", stderr="", duration_seconds=0)
    def cancel_environment(self, handle):
        self.calls.append("cancel")
    def destroy_environment(self, handle):
        self.calls.append("destroy")


def test_fenced_provider_checks_ownership_before_each_mutation():
    guard = FakeGuard("task-1")
    provider = FakeProvider()
    fenced = LeaseAwareExecutionProvider(provider, guard)
    handle = EnvironmentHandle(environment_id="a" * 64, task_id="task-1", image="img@sha256:" + "b" * 64)
    fenced.execute_command(handle, CommandRequest(argv=("pytest",)))
    assert provider.calls == ["execute"]
    guard.valid = False
    with pytest.raises(LeaseLostError):
        fenced.destroy_environment(handle)
    assert provider.calls == ["execute"]


def test_fenced_provider_rejects_cross_task_handle():
    guard = FakeGuard("task-1")
    provider = FakeProvider()
    fenced = LeaseAwareExecutionProvider(provider, guard)
    handle = EnvironmentHandle(environment_id="a" * 64, task_id="task-2", image="img@sha256:" + "b" * 64)
    with pytest.raises(LeaseLostError):
        fenced.cancel_environment(handle)
    assert provider.calls == []



def test_fenced_provider_cancels_command_when_lease_is_lost():
    import threading
    import time

    class BlockingProvider(FakeProvider):
        def __init__(self):
            super().__init__()
            self.started = threading.Event()
            self.cancelled = threading.Event()

        def execute_command(self, handle, request):
            self.calls.append("execute")
            self.started.set()
            self.cancelled.wait(2)
            return CommandResult(
                argv=request.argv, exit_code=137, stdout="", stderr="cancelled",
                duration_seconds=0.1,
            )

        def cancel_environment(self, handle):
            self.calls.append("cancel")
            self.cancelled.set()

    guard = FakeGuard("task-1")
    provider = BlockingProvider()
    fenced = LeaseAwareExecutionProvider(provider, guard)
    handle = EnvironmentHandle(
        environment_id="a" * 64, task_id="task-1",
        image="img@sha256:" + "b" * 64,
    )
    failures = []

    def execute():
        try:
            fenced.execute_command(handle, CommandRequest(argv=("pytest",)))
        except Exception as exc:
            failures.append(exc)

    thread = threading.Thread(target=execute)
    thread.start()
    assert provider.started.wait(1)
    guard.lost = True
    thread.join(2)
    assert not thread.is_alive()
    assert failures and isinstance(failures[0], LeaseLostError)
    assert provider.calls == ["execute", "cancel"]
