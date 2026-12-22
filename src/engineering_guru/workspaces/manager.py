"""Manage task-scoped Git worktrees and durable recovery manifests.

A checkpoint records the worktree identity, HEAD, dirty diff artifact, untracked
paths, and optional execution-environment identity. The worktree itself remains
on durable host storage; Docker containers are disposable and can be recreated.
"""

from __future__ import annotations

import json
import io
import tarfile
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field

from engineering_guru.artifacts.store import ArtifactRef, FileSystemArtifactStore

GitRunner = Callable[..., subprocess.CompletedProcess[bytes]]
_TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SHA = re.compile(r"^[0-9a-f]{40}$")


class WorkspaceError(RuntimeError):
    """Workspace creation or recovery could not be completed safely."""


class WorkspaceHandle(BaseModel):
    model_config = ConfigDict(frozen=True)

    task_id: str
    repository_path: Path
    workspace_path: Path
    branch: str
    base_commit: str = Field(pattern=r"^[0-9a-f]{40}$")


class WorkspaceCheckpoint(BaseModel):
    model_config = ConfigDict(frozen=True)

    task_id: str
    repository_path: str
    workspace_path: str
    branch: str
    head_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    dirty_diff: ArtifactRef
    untracked_paths: tuple[str, ...]
    untracked_archive: ArtifactRef | None = None
    environment_id: str | None = None
    environment_image: str | None = None
    created_at: datetime


class WorkspaceManager:
    """Create and recover one Git worktree per task on a durable local host."""

    def __init__(
        self,
        workspace_root: str | Path,
        checkpoint_root: str | Path,
        artifact_store: FileSystemArtifactStore,
        *,
        runner: GitRunner = subprocess.run,
        timeout_seconds: int = 60,
        max_diff_bytes: int = 25_000_000,
        lease_guard=None,
    ) -> None:
        if timeout_seconds <= 0 or max_diff_bytes <= 0:
            raise ValueError("Timeout and diff limits must be positive.")
        self.workspace_root = Path(workspace_root).expanduser().resolve()
        self.checkpoint_root = Path(checkpoint_root).expanduser().resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.checkpoint_root.mkdir(parents=True, exist_ok=True)
        self.artifact_store = artifact_store
        self._runner = runner
        self.timeout_seconds = timeout_seconds
        self.max_diff_bytes = max_diff_bytes
        self.lease_guard = lease_guard

    @staticmethod
    def _validate_task_id(task_id: str) -> str:
        if not _TASK_ID.fullmatch(task_id):
            raise ValueError("Task ID must contain only letters, digits, dot, underscore, or hyphen.")
        return task_id

    def _run_git(self, repository: Path, args: list[str], *, check: bool = True) -> bytes:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.checkpoint_root),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_LFS_SKIP_SMUDGE": "1",
            "LANG": "C.UTF-8",
        }
        command = ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never", "-C", str(repository), *args]
        try:
            result = self._runner(command, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=self.timeout_seconds, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise WorkspaceError("Git command could not complete within its execution boundary.") from exc
        if check and result.returncode != 0:
            detail = result.stderr.decode("utf-8", errors="replace")[-1500:]
            raise WorkspaceError(f"Git operation failed: {detail.strip()}")
        return result.stdout

    def _repository_root(self, path: str | Path) -> Path:
        candidate = Path(path).expanduser()
        if candidate.is_symlink() or not candidate.is_dir():
            raise ValueError("Repository path must be an existing, non-symlink directory.")
        resolved = candidate.resolve(strict=True)
        raw = self._run_git(resolved, ["rev-parse", "--show-toplevel"]).decode().strip()
        root = Path(raw).resolve(strict=True)
        if root != resolved:
            raise ValueError("Repository path must identify the Git worktree root.")
        return root

    def _manifest_path(self, task_id: str) -> Path:
        return self.checkpoint_root / f"{task_id}.json"

    def _assert_lease(self, task_id: str) -> None:
        if self.lease_guard is not None:
            if self.lease_guard.lease.task_id != task_id:
                raise WorkspaceError("Workspace operation belongs to a different task lease.")
            self.lease_guard.assert_owned()

    def create(self, repository_path: str | Path, task_id: str, *, base_ref: str = "HEAD") -> WorkspaceHandle:
        task_id = self._validate_task_id(task_id)
        self._assert_lease(task_id)
        repository = self._repository_root(repository_path)
        workspace = self.workspace_root / task_id
        manifest = self._manifest_path(task_id)
        if workspace.exists() or manifest.exists():
            raise WorkspaceError("A workspace or recovery manifest already exists for this task.")
        base_commit = self._run_git(repository, ["rev-parse", "--verify", f"{base_ref}^{{commit}}"]).decode().strip()
        if not _SHA.fullmatch(base_commit):
            raise WorkspaceError("Git returned an invalid base commit identifier.")
        branch = f"ega/task-{task_id}"
        self._run_git(repository, ["worktree", "add", "-b", branch, str(workspace), base_commit])
        return WorkspaceHandle(task_id=task_id, repository_path=repository,
            workspace_path=workspace, branch=branch, base_commit=base_commit)

    def recover(self, task_id: str) -> WorkspaceCheckpoint:
        task_id = self._validate_task_id(task_id)
        manifest_path = self._manifest_path(task_id)
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            checkpoint = WorkspaceCheckpoint.model_validate(payload)
        except FileNotFoundError as exc:
            raise WorkspaceError("No checkpoint exists for this task.") from exc
        except (OSError, ValueError) as exc:
            raise WorkspaceError("Checkpoint manifest is unreadable or invalid.") from exc

        workspace = Path(checkpoint.workspace_path).resolve()
        repository = Path(checkpoint.repository_path).resolve()
        if workspace.parent != self.workspace_root or workspace.name != task_id:
            raise WorkspaceError("Checkpoint workspace path is outside the configured workspace root.")
        if not workspace.is_dir() or workspace.is_symlink():
            raise WorkspaceError("Task worktree is missing; automatic reconstruction is not safe.")
        actual_root = Path(self._run_git(workspace, ["rev-parse", "--show-toplevel"]).decode().strip()).resolve()
        if actual_root != workspace:
            raise WorkspaceError("Worktree root does not match the checkpoint.")
        branch = self._run_git(workspace, ["branch", "--show-current"]).decode().strip()
        head = self._run_git(workspace, ["rev-parse", "HEAD"]).decode().strip()
        if branch != checkpoint.branch or head != checkpoint.head_commit:
            raise WorkspaceError("Worktree branch or HEAD differs from the last checkpoint.")
        common = Path(self._run_git(workspace, ["rev-parse", "--path-format=absolute", "--git-common-dir"]).decode().strip()).resolve()
        expected_common = Path(self._run_git(repository, ["rev-parse", "--path-format=absolute", "--git-common-dir"]).decode().strip()).resolve()
        if common != expected_common:
            raise WorkspaceError("Worktree is no longer attached to the expected repository.")
        self.artifact_store.get(checkpoint.dirty_diff)
        if checkpoint.untracked_archive is not None:
            self._restore_untracked(workspace, checkpoint)
        return checkpoint

    def _restore_untracked(self, workspace: Path, checkpoint: WorkspaceCheckpoint) -> None:
        """Restore only missing regular files from the checkpoint's bounded archive."""
        payload = self.artifact_store.get(checkpoint.untracked_archive)
        restored: set[str] = set()
        try:
            with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
                for member in archive.getmembers():
                    relative = Path(member.name)
                    if (relative.is_absolute() or not relative.parts
                            or any(part in {"", ".", ".."} for part in relative.parts)
                            or not member.isfile() or member.issym() or member.islnk()):
                        raise WorkspaceError("Untracked-file checkpoint contains an unsafe archive entry.")
                    name = relative.as_posix()
                    if name not in checkpoint.untracked_paths or name in restored:
                        raise WorkspaceError("Untracked-file checkpoint does not match its manifest.")
                    destination = workspace / relative
                    parent = destination.parent.resolve()
                    if parent != workspace and workspace not in parent.parents:
                        raise WorkspaceError("Untracked-file restore path escapes the worktree.")
                    if destination.exists() or destination.is_symlink():
                        continue
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    source = archive.extractfile(member)
                    if source is None:
                        raise WorkspaceError("Untracked-file checkpoint entry cannot be read.")
                    with source, destination.open("xb") as output:
                        output.write(source.read(self.max_diff_bytes + 1))
                    restored.add(name)
        except (tarfile.TarError, OSError) as exc:
            raise WorkspaceError("Untracked-file checkpoint archive is unreadable.") from exc

    def checkpoint(
        self,
        handle: WorkspaceHandle,
        *,
        environment_id: str | None = None,
        environment_image: str | None = None,
    ) -> WorkspaceCheckpoint:
        task_id = self._validate_task_id(handle.task_id)
        self._assert_lease(task_id)
        workspace = handle.workspace_path.resolve(strict=True)
        repository = self._repository_root(handle.repository_path)
        if workspace.parent != self.workspace_root or workspace.name != task_id:
            raise WorkspaceError("Workspace handle points outside the configured workspace root.")
        branch = self._run_git(workspace, ["branch", "--show-current"]).decode().strip()
        if branch != handle.branch:
            raise WorkspaceError("Workspace branch changed unexpectedly.")
        head = self._run_git(workspace, ["rev-parse", "HEAD"]).decode().strip()
        if not _SHA.fullmatch(head):
            raise WorkspaceError("Git returned an invalid HEAD identifier.")
        diff = self._run_git(workspace, ["diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD"])
        if len(diff) > self.max_diff_bytes:
            raise WorkspaceError("Workspace diff exceeds the configured checkpoint limit.")
        untracked_raw = self._run_git(workspace, ["ls-files", "--others", "--exclude-standard", "-z"])
        untracked = tuple(sorted(path.decode("utf-8", errors="strict") for path in untracked_raw.split(b"\\0") if path))
        archive_buffer = io.BytesIO()
        archive_size = 0
        with tarfile.open(fileobj=archive_buffer, mode="w:gz") as archive:
            for name in untracked:
                relative = Path(name)
                if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
                    raise WorkspaceError("Git reported an unsafe untracked path.")
                source = workspace / relative
                resolved_parent = source.parent.resolve()
                if resolved_parent != workspace and workspace not in resolved_parent.parents:
                    raise WorkspaceError("Untracked file path escapes the worktree.")
                current = workspace
                for part in relative.parts[:-1]:
                    current = current / part
                    if current.is_symlink():
                        raise WorkspaceError("Untracked file path traverses a symbolic link.")
                if source.is_symlink() or not source.is_file():
                    raise WorkspaceError("Untracked checkpoint supports regular files only.")
                data = source.read_bytes()
                archive_size += len(data)
                if archive_size > self.max_diff_bytes:
                    raise WorkspaceError("Untracked files exceed the configured checkpoint limit.")
                info = tarfile.TarInfo(name=relative.as_posix())
                info.size = len(data)
                info.mode = 0o600
                archive.addfile(info, io.BytesIO(data))
        self._assert_lease(task_id)
        diff_ref = self.artifact_store.put(diff, media_type="application/vnd.git.diff")
        archive_ref = self.artifact_store.put(
            archive_buffer.getvalue(), media_type="application/vnd.ega.untracked-files+tar+gzip"
        )
        checkpoint = WorkspaceCheckpoint(
            task_id=task_id, repository_path=str(repository), workspace_path=str(workspace),
            branch=branch, head_commit=head, dirty_diff=diff_ref,
            untracked_paths=untracked, untracked_archive=archive_ref, environment_id=environment_id,
            environment_image=environment_image, created_at=datetime.now(timezone.utc),
        )
        self._assert_lease(task_id)
        manifest_path = self._manifest_path(task_id)
        fd, temporary_name = tempfile.mkstemp(prefix=f".{task_id}-", dir=self.checkpoint_root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(checkpoint.model_dump_json(indent=2))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_name, manifest_path)
            directory_fd = os.open(self.checkpoint_root, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
        return checkpoint

    def remove(self, handle: WorkspaceHandle) -> None:
        """Remove a task worktree; caller must ensure task retention policy permits it."""
        task_id = self._validate_task_id(handle.task_id)
        self._assert_lease(task_id)
        workspace = handle.workspace_path.resolve()
        if workspace.parent != self.workspace_root or workspace.name != task_id:
            raise WorkspaceError("Workspace handle points outside the configured workspace root.")
        repository = self._repository_root(handle.repository_path)
        self._run_git(repository, ["worktree", "remove", "--force", str(workspace)])
        self._run_git(repository, ["worktree", "prune"])
        try:
            self._manifest_path(task_id).unlink()
        except FileNotFoundError:
            pass
