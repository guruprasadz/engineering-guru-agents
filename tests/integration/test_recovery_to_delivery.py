"""Cross-component recovery-to-delivery integration test using local Git and fake remote APIs."""

import subprocess
from pathlib import Path

from engineering_guru.application.services import create_project, create_task
from engineering_guru.artifacts.store import FileSystemArtifactStore
from engineering_guru.delivery.github import GitHubDeliveryService, MergeEvidence
from engineering_guru.domain.models import TaskState
from engineering_guru.persistence.database import Base, create_database_engine, create_session_factory
from engineering_guru.policy.engine import PolicyEngine
from engineering_guru.policy.models import Capability
from engineering_guru.workflow.orchestrator import WorkflowOrchestrator
from engineering_guru.workspaces.manager import WorkspaceManager


class FakePusher:
    def push(self, workspace, repository, branch, token):
        return None


class FakeGitHub:
    def create_pull_request(self, repository, **kwargs):
        return {"number": 77, "state": "open", **kwargs}

    def get_pull_request(self, repository, number):
        return {
            "state": "open",
            "head": {"sha": "a" * 40},
            "base": {"sha": "b" * 40},
        }

    def list_check_runs(self, repository, ref):
        return [{"name": "ci", "status": "completed", "conclusion": "success"}]

    def list_reviews(self, repository, number):
        return [{"user": {"login": "reviewer"}, "state": "APPROVED"}]

    def merge_pull_request(self, repository, number, *, expected_head_sha):
        return {"merged": True, "sha": "c" * 40}


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    return result.stdout.strip()


def test_task_survives_workspace_recovery_and_completes_approved_delivery(tmp_path):
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    repository = tmp_path / "repository"
    repository.mkdir()
    git(repository, "init")
    git(repository, "config", "user.name", "Integration Test")
    git(repository, "config", "user.email", "integration@example.invalid")
    (repository / "README.md").write_text("initial\n", encoding="utf-8")
    git(repository, "add", "README.md")
    git(repository, "commit", "-m", "initial")
    base_commit = git(repository, "rev-parse", "HEAD")

    artifact_root = tmp_path / "artifacts"
    workspace_root = tmp_path / "workspaces"
    checkpoint_root = tmp_path / "checkpoints"
    store = FileSystemArtifactStore(artifact_root)
    workspaces = WorkspaceManager(workspace_root, checkpoint_root, store)

    with factory() as session:
        project = create_project(session, "integration", "https://github.com/example/repo")
        task = create_task(session, project.id, "Implement and deliver a tested change")
        orchestrator = WorkflowOrchestrator()
        current = TaskState.RECEIVED
        version = 0
        for target in (
            TaskState.DISCOVERY, TaskState.SPECIFICATION, TaskState.PLANNING,
            TaskState.READY, TaskState.IMPLEMENTING, TaskState.VERIFYING,
            TaskState.REVIEWING, TaskState.DELIVERING,
        ):
            orchestrator.transition(
                session, task.id, target, expected_state=current,
                expected_version=version, reason=f"Integration step: {target.value}",
            )
            current = target
            version += 1

        handle = workspaces.create(repository, task.id, base_ref=base_commit)
        (handle.workspace_path / "health.py").write_text(
            "def health():\n    return {'status': 'ok'}\n", encoding="utf-8"
        )
        git(handle.workspace_path, "add", "health.py")
        checkpoint = workspaces.checkpoint(handle)
        sequence = orchestrator.record_checkpoint(
            session, task.id, current_step="delivery",
            completed_steps=["discovery", "specification", "planning",
                             "implementation", "verification", "review"],
            next_action="push branch and open pull request",
            artifact_refs=[checkpoint.dirty_diff.model_dump(mode="json")],
            workspace_checkpoint=checkpoint.model_dump(mode="json"),
            verification_status="passed",
        )
        assert sequence > 1

        # Simulate a new process: rebuild both managers and recover from durable state.
        recovered_workspaces = WorkspaceManager(workspace_root, checkpoint_root, store)
        restored_checkpoint = recovered_workspaces.recover(task.id)
        recovered = WorkflowOrchestrator().recover(session, task.id)
        assert restored_checkpoint.branch == handle.branch
        assert recovered.task.state == TaskState.DELIVERING
        assert recovered.latest_checkpoint["verification_status"] == "passed"
        assert recovered.last_event_sequence == sequence
        assert store.get(checkpoint.dirty_diff)

        policy = PolicyEngine()
        delivery = GitHubDeliveryService(FakeGitHub(), policy, pusher=FakePusher())
        pr = delivery.push_and_create_pull_request(
            session, workspace=str(handle.workspace_path), repository="example/repo",
            task_id=task.id, branch=handle.branch, base="main",
            title="Implement health endpoint", body="Verified change.",
            actor="delivery-agent", token="fake-short-lived-token",
        )
        assert pr["number"] == 77

        evidence = MergeEvidence(
            verified_head_sha="a" * 40, verified_base_sha="b" * 40,
            required_check_names=("ci",), acceptance_criteria_complete=True,
            blocking_findings=0,
        )
        resource = f"example/repo:pull/77:head/{evidence.verified_head_sha}"
        approval = policy.request_approval(
            session, task.id, Capability.MERGE, resource,
            requested_by="delivery-agent", reason="Independent verification passed",
            idempotency_key="integration-merge",
        )
        policy.decide_approval(
            session, approval.approval_id, approved=True,
            decided_by="human-reviewer", reason="Reviewed evidence and CI",
        )
        merged = delivery.merge_if_eligible(
            session, repository="example/repo", pull_request_number=77,
            task_id=task.id, actor="delivery-service",
            approval_id=approval.approval_id, evidence=evidence,
        )
        assert merged["merged"] is True

        orchestrator.transition(
            session, task.id, TaskState.COMPLETED,
            expected_state=TaskState.DELIVERING, expected_version=version,
            reason="Approved pull request merged",
        )
        assert orchestrator.recover(session, task.id).task.state == TaskState.COMPLETED

    engine.dispose()
