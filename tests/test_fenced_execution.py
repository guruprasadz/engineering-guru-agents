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
