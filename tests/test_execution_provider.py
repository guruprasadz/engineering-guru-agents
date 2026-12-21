"""Tests for Docker execution isolation and provider contracts."""
from pathlib import Path
import subprocess
import pytest
from engineering_guru.execution.contracts import (
    CommandRequest, EnvironmentHandle, EnvironmentRequest, EnvironmentStatus, ResourceLimits,
)
from engineering_guru.execution.docker import DockerExecutionProvider
from engineering_guru.execution.errors import ExecutionTimeoutError

IMAGE = "registry.example/ega-python@sha256:" + "a" * 64
CONTAINER = "b" * 64

class FakeDocker:
    def __init__(self, results=None):
        self.calls = []
        self.results = list(results or [])
    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if self.results:
            result = self.results.pop(0)
            if isinstance(result, BaseException):
                raise result
            return result
        return subprocess.CompletedProcess(command, 0, stdout=CONTAINER, stderr="")

def provider(fake):
    return DockerExecutionProvider(allowed_images={IMAGE}, runner=fake)

def handle():
    return EnvironmentHandle(environment_id=CONTAINER, task_id="t", image=IMAGE)

def test_create_environment_applies_isolation_and_resource_controls(tmp_path: Path):
    fake = FakeDocker()
    result = provider(fake).create_environment(EnvironmentRequest(
        task_id="task-1", workspace_path=tmp_path, image=IMAGE,
        resources=ResourceLimits(cpu_cores=1.5, memory_mb=1024, pids_limit=128)))
    command = fake.calls[0][0]
    assert result.environment_id == CONTAINER
    assert "--network" in command and command[command.index("--network") + 1] == "none"
    assert "--read-only" in command
    assert command[command.index("--user") + 1] == "10001:10001"
    assert command[command.index("--cap-drop") + 1] == "ALL"
    assert "--privileged" not in command
    assert not any("docker.sock" in item for item in command)
    assert command[command.index("--memory") + 1] == "1024m"
    assert command[command.index("--pids-limit") + 1] == "128"
    assert "--pull=never" in command

def test_unapproved_or_mutable_image_is_rejected(tmp_path: Path):
    fake = FakeDocker()
    docker = provider(fake)
    with pytest.raises(ValueError, match="digest"):
        EnvironmentRequest(task_id="t", workspace_path=tmp_path, image="python:3.13")
    with pytest.raises(ValueError, match="approved"):
        docker.create_environment(EnvironmentRequest(
            task_id="t", workspace_path=tmp_path, image="other/image@sha256:" + "c" * 64))
    assert fake.calls == []

def test_command_uses_argument_vector_and_workspace_relative_directory():
    fake = FakeDocker([subprocess.CompletedProcess([], 0, stdout="ok", stderr="")])
    result = provider(fake).execute_command(handle(), CommandRequest(
        argv=("python", "-m", "pytest", "-q"), working_directory="service",
        environment={"CI": "true"}, timeout_seconds=30))
    command = fake.calls[0][0]
    assert command[1:3] == ["exec", "--workdir"]
    assert command[3] == "/workspace/service"
    assert "python" in command and "-m" in command
    assert result.stdout == "ok"
    assert result.exit_code == 0

def test_nonzero_command_exit_code_is_returned_as_a_result():
    fake = FakeDocker([subprocess.CompletedProcess([], 7, stdout="partial", stderr="test failed")])
    result = provider(fake).execute_command(handle(), CommandRequest(argv=("pytest", "-q")))
    assert result.exit_code == 7
    assert result.stderr == "test failed"

@pytest.mark.parametrize("path", ["../outside", "a/../../outside", "/etc"])
def test_command_rejects_workspace_escape(path):
    with pytest.raises(ValueError, match="relative|traverse"):
        CommandRequest(argv=("cat", "file"), working_directory=path)

def test_command_timeout_stops_environment():
    fake = FakeDocker([
        subprocess.TimeoutExpired(["docker", "exec"], 1),
        subprocess.CompletedProcess([], 0, stdout=CONTAINER, stderr=""),
    ])
    with pytest.raises(ExecutionTimeoutError, match="environment was stopped"):
        provider(fake).execute_command(handle(), CommandRequest(argv=("pytest",), timeout_seconds=1))
    assert fake.calls[1][0][1] == "kill"

def test_inspection_and_cleanup_are_idempotent_for_missing_container():
    fake = FakeDocker([
        subprocess.CompletedProcess([], 1, stdout="", stderr="Error: No such object: missing"),
        subprocess.CompletedProcess([], 1, stdout="", stderr="Error: No such container: missing"),
    ])
    docker = provider(fake)
    assert docker.inspect_environment(handle()).status == EnvironmentStatus.MISSING
    docker.destroy_environment(handle())

def test_environment_variables_are_allowlisted():
    with pytest.raises(ValueError, match="not allowlisted"):
        CommandRequest(argv=("env",), environment={"AWS_SECRET_ACCESS_KEY": "secret"})
