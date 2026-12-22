import subprocess

import pytest

from engineering_guru.artifacts.store import FileSystemArtifactStore
from engineering_guru.workspaces.manager import WorkspaceError, WorkspaceManager


def git(path, *args):
    result = subprocess.run(["git", "-C", str(path), *args], check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return result.stdout.strip()


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.invalid")
    (root / "README.md").write_text("initial\n", encoding="utf-8")
    git(root, "add", "README.md")
    git(root, "commit", "-m", "initial")
    return root


@pytest.fixture
def manager(tmp_path):
    artifacts = FileSystemArtifactStore(tmp_path / "artifacts")
    return WorkspaceManager(tmp_path / "workspaces", tmp_path / "checkpoints", artifacts)


def test_create_checkpoint_and_recover_worktree(repository, manager):
    handle = manager.create(repository, "task-1")
    assert handle.workspace_path.is_dir()
    assert git(handle.workspace_path, "branch", "--show-current") == handle.branch
    (handle.workspace_path / "README.md").write_text("changed\n", encoding="utf-8")
    (handle.workspace_path / "new.txt").write_text("new file\n", encoding="utf-8")

    checkpoint = manager.checkpoint(handle, environment_id="a" * 64,
        environment_image="registry.example/ega@sha256:" + "b" * 64)
    assert checkpoint.untracked_paths == ("new.txt",)
    assert manager.artifact_store.get(checkpoint.dirty_diff)

    recovered = manager.recover("task-1")
    assert recovered.head_commit == checkpoint.head_commit
    assert recovered.environment_id == "a" * 64


def test_recovery_fails_closed_when_worktree_is_missing(repository, manager):
    handle = manager.create(repository, "task-2")
    manager.checkpoint(handle)
    import shutil
    shutil.rmtree(handle.workspace_path)
    with pytest.raises(WorkspaceError, match="missing"):
        manager.recover("task-2")


def test_task_id_cannot_escape_workspace_root(repository, manager):
    with pytest.raises(ValueError, match="Task ID"):
        manager.create(repository, "../outside")


def test_duplicate_workspace_is_rejected(repository, manager):
    manager.create(repository, "task-3")
    with pytest.raises(WorkspaceError, match="already exists"):
        manager.create(repository, "task-3")



def test_workspace_creation_requires_current_lease(tmp_path, repository):
    class Guard:
        class Lease:
            task_id = "task-fenced"
        lease = Lease()

        def assert_owned(self):
            raise RuntimeError("lease expired")

    artifacts = FileSystemArtifactStore(tmp_path / "guarded-artifacts")
    manager = WorkspaceManager(
        tmp_path / "guarded-workspaces", tmp_path / "guarded-checkpoints",
        artifacts, lease_guard=Guard(),
    )
    with pytest.raises(RuntimeError, match="lease expired"):
        manager.create(repository, "task-fenced")
    assert not (tmp_path / "guarded-workspaces" / "task-fenced").exists()


def test_recovery_restores_missing_untracked_files_from_checkpoint(repository, manager):
    handle = manager.create(repository, "task-untracked")
    (handle.workspace_path / "generated.txt").write_text("important generated data\n", encoding="utf-8")
    checkpoint = manager.checkpoint(handle)
    (handle.workspace_path / "generated.txt").unlink()

    recovered = manager.recover("task-untracked")

    assert recovered.untracked_paths == ("generated.txt",)
    assert (handle.workspace_path / "generated.txt").read_text(encoding="utf-8") == "important generated data\n"
