from types import SimpleNamespace

import pytest

from engineering_guru.agents.contracts import (
    FileChangeKind, ImplementationProposal, ProposedFileChange,
)
from engineering_guru.execution.contracts import CommandResult
from engineering_guru.execution.workspace_runner import (
    WorkspaceExecutionAdapter,
)


class FakeWorkspaces:
    pass


class FakeExecution:
    def __init__(self):
        self.created = []
        self.commands = []
        self.destroyed = []

    def create_environment(self, request):
        self.created.append(request)
        return SimpleNamespace(environment_id="container")

    def execute_command(self, handle, request):
        self.commands.append(request)
        return CommandResult(
            argv=request.argv, exit_code=0, stdout="ok", stderr="", duration_seconds=0.1
        )

    def destroy_environment(self, handle):
        self.destroyed.append(handle)


def proposal(*changes):
    return ImplementationProposal(
        summary="test", changes=tuple(changes), test_plan=("pytest",)
    )


def change(path, kind, content=None):
    return ProposedFileChange(
        path=path, kind=kind, content=content, rationale="test fixture"
    )


def adapter(tmp_path, execution=None):
    return WorkspaceExecutionAdapter(
        FakeWorkspaces(), execution or FakeExecution(),
        image="python@sha256:" + "a" * 64,
    )


def test_applies_create_update_and_delete_atomically(tmp_path):
    runner = adapter(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "old.txt").write_text("old", encoding="utf-8")
    (root / "remove.txt").write_text("remove", encoding="utf-8")
    handle = SimpleNamespace(workspace_path=root)
    changed = runner.apply_proposal(handle, proposal(
        change("new/file.txt", FileChangeKind.CREATE, "created"),
        change("old.txt", FileChangeKind.UPDATE, "updated"),
        change("remove.txt", FileChangeKind.DELETE),
    ))
    assert changed == ("new/file.txt", "old.txt", "remove.txt")
    assert (root / "new/file.txt").read_text() == "created"
    assert (root / "old.txt").read_text() == "updated"
    assert not (root / "remove.txt").exists()


@pytest.mark.parametrize("path", ["../escape", "/etc/passwd", ".git/config", "a/../../b"])
def test_rejects_unsafe_proposal_paths(tmp_path, path):
    runner = adapter(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    with pytest.raises(ValueError):
        runner.apply_proposal(
            SimpleNamespace(workspace_path=root),
            proposal(change(path, FileChangeKind.CREATE, "bad")),
        )


def test_rejects_symlink_parent(tmp_path):
    runner = adapter(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "linked").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic link"):
        runner.apply_proposal(
            SimpleNamespace(workspace_path=root),
            proposal(change("linked/pwned.txt", FileChangeKind.CREATE, "bad")),
        )
    assert not (outside / "pwned.txt").exists()


def test_verification_always_destroys_environment(tmp_path):
    execution = FakeExecution()
    runner = adapter(tmp_path, execution)
    root = tmp_path / "workspace"
    root.mkdir()
    workspace = SimpleNamespace(workspace_path=root)
    results = runner.verify(workspace, "task-1", [("python", "-m", "pytest")])
    assert results[0].exit_code == 0
    assert execution.commands[0].argv == ("python", "-m", "pytest")
    assert len(execution.destroyed) == 1


def test_verification_checks_lease_before_start(tmp_path):
    execution = FakeExecution()
    runner = adapter(tmp_path, execution)
    root = tmp_path / "workspace"
    root.mkdir()

    class LostLease:
        def assert_owned(self):
            raise RuntimeError("lease lost")

    with pytest.raises(RuntimeError, match="lease lost"):
        runner.verify(SimpleNamespace(workspace_path=root), "task-1", [("pytest",)],
                      lease_guard=LostLease())
    assert not execution.created


def test_idempotent_proposal_replay_accepts_already_applied_content(tmp_path):
    runner = adapter(tmp_path)
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "created.txt").write_text("same", encoding="utf-8")
    (root / "updated.txt").write_text("same", encoding="utf-8")
    handle = SimpleNamespace(workspace_path=root)
    changed = runner.apply_proposal(
        handle,
        proposal(
            change("created.txt", FileChangeKind.CREATE, "same"),
            change("updated.txt", FileChangeKind.UPDATE, "same"),
            change("already-deleted.txt", FileChangeKind.DELETE),
        ),
        idempotent=True,
    )
    assert changed == ("created.txt", "updated.txt", "already-deleted.txt")
