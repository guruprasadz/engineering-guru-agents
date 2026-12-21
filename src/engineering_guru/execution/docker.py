"""Docker CLI implementation of the isolated execution provider."""
from __future__ import annotations
import re
import subprocess
from time import monotonic
from typing import Callable
from uuid import uuid4
from engineering_guru.execution.contracts import (
    CommandRequest, CommandResult, EnvironmentHandle, EnvironmentInspection,
    EnvironmentRequest, EnvironmentStatus,
)
from engineering_guru.execution.errors import ExecutionProviderError, ExecutionTimeoutError

Runner = Callable[..., subprocess.CompletedProcess[str]]
_CONTAINER_ID = re.compile(r"^[0-9a-f]{64}$")

class _DockerCommandTimeout(ExecutionProviderError):
    pass

class DockerExecutionProvider:
    """Runs commands in non-root, network-isolated Docker containers."""
    def __init__(self, *, allowed_images: set[str] | frozenset[str],
                 docker_binary: str = "docker", runner: Runner = subprocess.run,
                 operation_timeout_seconds: int = 30) -> None:
        self._allowed_images = frozenset(allowed_images)
        self._docker_binary = docker_binary
        self._runner = runner
        self._operation_timeout_seconds = operation_timeout_seconds
        if not self._allowed_images:
            raise ValueError("At least one approved execution image is required.")

    def _run(self, arguments: list[str], *, timeout: int,
             allow_failure: bool = False) -> subprocess.CompletedProcess[str]:
        try:
            result = self._runner([self._docker_binary, *arguments], text=True,
                capture_output=True, check=False, timeout=timeout)
        except FileNotFoundError as exc:
            raise ExecutionProviderError("Docker CLI was not found on the execution host.") from exc
        except subprocess.TimeoutExpired as exc:
            raise _DockerCommandTimeout("Docker CLI operation timed out.") from exc
        if result.returncode != 0 and not allow_failure:
            detail = (result.stderr or result.stdout or "Docker command failed").strip()
            raise ExecutionProviderError(detail[-2000:])
        return result

    @staticmethod
    def _validate_handle(handle: EnvironmentHandle) -> None:
        if not _CONTAINER_ID.fullmatch(handle.environment_id):
            raise ValueError("Invalid environment identifier.")

    def create_environment(self, request: EnvironmentRequest) -> EnvironmentHandle:
        if request.image not in self._allowed_images:
            raise ValueError("Execution image is not in the provider's approved image set.")
        original_path = request.workspace_path.expanduser()
        if original_path.is_symlink():
            raise ValueError("Workspace root cannot be a symbolic link.")
        try:
            workspace = original_path.resolve(strict=True)
        except OSError as exc:
            raise ValueError("Workspace directory does not exist.") from exc
        if not workspace.is_dir():
            raise ValueError("Workspace path must be an existing directory.")
        if "," in str(workspace):
            raise ValueError("Workspace paths containing commas are not supported by Docker mounts.")
        limits = request.resources
        args = [
            "run", "--detach", "--pull=never", "--name", f"ega-{uuid4().hex}",
            "--label", "ega.managed=true", "--label", f"ega.task_id={request.task_id}",
            "--network", "none", "--read-only", "--user", "10001:10001",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--pids-limit", str(limits.pids_limit), "--memory", f"{limits.memory_mb}m",
            "--cpus", str(limits.cpu_cores), "--init",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=256m",
            "--mount", f"type=bind,src={workspace},dst=/workspace,rw",
            "--workdir", "/workspace", request.image, "sleep", "infinity",
        ]
        result = self._run(args, timeout=self._operation_timeout_seconds)
        container_id = result.stdout.strip()
        if not _CONTAINER_ID.fullmatch(container_id):
            raise ExecutionProviderError("Docker returned an invalid container identifier.")
        return EnvironmentHandle(environment_id=container_id, task_id=request.task_id, image=request.image)

    def inspect_environment(self, handle: EnvironmentHandle) -> EnvironmentInspection:
        self._validate_handle(handle)
        result = self._run(["inspect", "--format={{.State.Status}}", handle.environment_id],
            timeout=self._operation_timeout_seconds, allow_failure=True)
        if result.returncode != 0:
            detail = (result.stderr or "").lower()
            if "no such object" in detail or "no such container" in detail:
                status = EnvironmentStatus.MISSING
            else:
                raise ExecutionProviderError((result.stderr or "Docker inspect failed").strip()[-2000:])
        else:
            status = (EnvironmentStatus.RUNNING if result.stdout.strip().lower() == "running"
                      else EnvironmentStatus.STOPPED)
        return EnvironmentInspection(environment_id=handle.environment_id, status=status)

    def execute_command(self, handle: EnvironmentHandle, request: CommandRequest) -> CommandResult:
        self._validate_handle(handle)
        cwd = "/workspace" if request.working_directory == "." else "/workspace/" + request.working_directory
        args = ["exec", "--workdir", cwd]
        for key, value in sorted(request.environment.items()):
            args.extend(["--env", f"{key}={value}"])
        args.extend([handle.environment_id, *request.argv])
        started = monotonic()
        try:
            result = self._run(args, timeout=request.timeout_seconds, allow_failure=True)
        except _DockerCommandTimeout as exc:
            try:
                self.cancel_environment(handle)
            except ExecutionProviderError:
                pass
            raise ExecutionTimeoutError(
                f"Command exceeded {request.timeout_seconds}s; environment was stopped."
            ) from exc
        return CommandResult(argv=request.argv, exit_code=result.returncode,
            stdout=result.stdout, stderr=result.stderr,
            duration_seconds=max(0.0, monotonic() - started))

    def cancel_environment(self, handle: EnvironmentHandle) -> None:
        self._validate_handle(handle)
        result = self._run(["kill", handle.environment_id],
            timeout=self._operation_timeout_seconds, allow_failure=True)
        if result.returncode != 0:
            detail = (result.stderr or "").lower()
            if "no such container" in detail or "is not running" in detail:
                return
            raise ExecutionProviderError((result.stderr or "Docker kill failed").strip()[-2000:])

    def destroy_environment(self, handle: EnvironmentHandle) -> None:
        self._validate_handle(handle)
        result = self._run(["rm", "--force", handle.environment_id],
            timeout=self._operation_timeout_seconds, allow_failure=True)
        if result.returncode != 0:
            detail = (result.stderr or "").lower()
            if "no such container" in detail:
                return
            raise ExecutionProviderError((result.stderr or "Docker remove failed").strip()[-2000:])
