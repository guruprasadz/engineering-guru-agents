"""Task-scoped proposal application and isolated command execution.

This adapter joins the existing Git worktree manager and execution-provider
boundary. It does not choose commands, grant permissions, or deliver changes.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path, PurePosixPath
from typing import Iterable

from engineering_guru.agents.contracts import (
    FileChangeKind,
    ImplementationProposal,
    VerificationCommandResult,
)
from engineering_guru.execution.contracts import (
    CommandRequest,
    EnvironmentRequest,
    ResourceLimits,
)
from engineering_guru.execution.provider import ExecutionProvider
from engineering_guru.workspaces.manager import WorkspaceHandle, WorkspaceManager


class WorkspaceExecutionError(RuntimeError):
    """A proposal could not be applied or a verification command failed."""


class WorkspaceExecutionAdapter:
    """Apply a validated proposal and run explicitly configured commands in Docker."""

    def __init__(
        self,
        workspaces: WorkspaceManager,
        execution: ExecutionProvider,
        *,
        image: str,
        resources: ResourceLimits | None = None,
        command_timeout_seconds: int = 900,
        max_output_chars: int = 12_000,
    ) -> None:
        if not image:
            raise ValueError("An approved, digest-pinned execution image is required.")
        if command_timeout_seconds < 1 or command_timeout_seconds > 3600:
            raise ValueError("command_timeout_seconds must be between 1 and 3600.")
        if max_output_chars < 100:
            raise ValueError("max_output_chars must be at least 100.")
        self.workspaces = workspaces
        self.execution = execution
        self.image = image
        self.resources = resources or ResourceLimits()
        self.command_timeout_seconds = command_timeout_seconds
        self.max_output_chars = max_output_chars

    @staticmethod
    def _target(root: Path, relative: str) -> Path:
        path = PurePosixPath(relative)
        if path.is_absolute() or not path.parts or any(
            part in {"", ".", ".."} for part in path.parts
        ):
            raise ValueError(f"Unsafe workspace-relative path: {relative!r}")
        if path.parts[0] == ".git":
            raise ValueError("Proposals cannot modify Git metadata.")
        target = root.joinpath(*path.parts)
        current = root
        for part in path.parts[:-1]:
            current = current / part
            if current.is_symlink():
                raise ValueError(f"Proposal path traverses a symbolic link: {relative!r}")
        if target.is_symlink():
            raise ValueError(f"Proposal target cannot be a symbolic link: {relative!r}")
        resolved_parent = target.parent.resolve()
        if resolved_parent != root and root not in resolved_parent.parents:
            raise ValueError(f"Proposal path escapes the workspace: {relative!r}")
        return target

    def apply_proposal(
        self, workspace: WorkspaceHandle, proposal: ImplementationProposal, *,
        idempotent: bool = False,
    ) -> tuple[str, ...]:
        root = workspace.workspace_path.resolve(strict=True)
        if root.is_symlink() or not root.is_dir():
            raise WorkspaceExecutionError("Workspace must be an existing non-symlink directory.")
        changed: list[str] = []
        for change in proposal.changes:
            target = self._target(root, change.path)
            if change.kind == FileChangeKind.CREATE and target.exists():
                if idempotent and target.is_file() and target.read_text(encoding="utf-8") == (change.content or ""):
                    changed.append(change.path)
                    continue
                raise WorkspaceExecutionError(f"Create target already exists: {change.path}")
            if change.kind == FileChangeKind.UPDATE and not target.is_file():
                raise WorkspaceExecutionError(f"Update target is not an existing file: {change.path}")
            if (idempotent and change.kind == FileChangeKind.UPDATE
                    and target.read_text(encoding="utf-8") == (change.content or "")):
                changed.append(change.path)
                continue
            if change.kind == FileChangeKind.DELETE:
                if not target.is_file():
                    if idempotent and not target.exists():
                        changed.append(change.path)
                        continue
                    raise WorkspaceExecutionError(f"Delete target is not an existing file: {change.path}")
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                # Re-check after directory creation to reject a symlink introduced
                # between initial validation and the write.
                target = self._target(root, change.path)
                descriptor, temporary = tempfile.mkstemp(prefix=".ega-", dir=target.parent)
                try:
                    with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
                        stream.write(change.content or "")
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, target)
                except BaseException:
                    try:
                        os.unlink(temporary)
                    except FileNotFoundError:
                        pass
                    raise
            changed.append(change.path)
        return tuple(changed)

    def verify(
        self,
        workspace: WorkspaceHandle,
        task_id: str,
        commands: Iterable[tuple[str, ...]],
        *,
        lease_guard=None,
        image: str | None = None,
        resources: ResourceLimits | None = None,
        command_timeout_seconds: int | None = None,
    ) -> tuple[VerificationCommandResult, ...]:
        """Run argv-only commands; a non-zero exit remains explicit evidence."""
        if lease_guard is not None:
            lease_guard.assert_owned()
        environment = self.execution.create_environment(EnvironmentRequest(
            task_id=task_id,
            workspace_path=workspace.workspace_path,
            image=image or self.image,
            resources=resources or self.resources,
        ))
        results: list[VerificationCommandResult] = []
        try:
            for argv in commands:
                if lease_guard is not None:
                    lease_guard.assert_owned()
                result = self.execution.execute_command(
                    environment,
                    CommandRequest(
                        argv=tuple(argv),
                        timeout_seconds=command_timeout_seconds or self.command_timeout_seconds,
                        environment={"CI": "1", "PYTHONUNBUFFERED": "1"},
                    ),
                )
                results.append(VerificationCommandResult(
                    command=" ".join(argv),
                    exit_code=result.exit_code,
                    stdout=result.stdout[-self.max_output_chars:],
                    stderr=result.stderr[-self.max_output_chars:],
                ))
        finally:
            self.execution.destroy_environment(environment)
        return tuple(results)
