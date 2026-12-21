"""GitHub delivery policy, evidence, and credential handling tests."""

import json
from types import SimpleNamespace

import pytest

from engineering_guru.application.services import create_project, create_task
from engineering_guru.domain.errors import ConflictError
from engineering_guru.delivery.github import (
    GitBranchPusher, GitHubApiClient, GitHubDeliveryService, MergeEvidence,
)
from engineering_guru.persistence.database import Base, create_database_engine, create_session_factory
from engineering_guru.policy.engine import PolicyEngine
from engineering_guru.policy.models import Capability


@pytest.fixture
def session():
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory() as db:
        yield db
    engine.dispose()


def make_task(session):
    project = create_project(session, "delivery-test", "https://github.com/example/repo")
    return create_task(session, project.id, "Deliver a verified change")


class FakeClient:
    def __init__(self):
        self.pr = {
            "state": "open",
            "head": {"sha": "a" * 40},
            "base": {"sha": "b" * 40},
        }
        self.checks = [{"name": "ci", "status": "completed", "conclusion": "success"}]
        self.reviews = [{"user": {"login": "reviewer"}, "state": "APPROVED"}]
        self.merged = False

    def create_pull_request(self, repository, **kwargs):
        return {"number": 42, **kwargs}

    def get_pull_request(self, repository, number):
        return self.pr

    def list_check_runs(self, repository, ref):
        return self.checks

    def list_reviews(self, repository, number):
        return self.reviews

    def merge_pull_request(self, repository, number, *, expected_head_sha):
        assert expected_head_sha == "a" * 40
        self.merged = True
        return {"merged": True, "sha": "c" * 40}


class FakePusher:
    def __init__(self):
        self.called = False

    def push(self, workspace, repository, branch, token):
        self.called = True
        return SimpleNamespace(repository=repository, branch=branch)


def make_service():
    client = FakeClient()
    pusher = FakePusher()
    return GitHubDeliveryService(client, PolicyEngine(), pusher=pusher), client, pusher


def test_push_and_pr_creation_are_policy_gated(session):
    task = make_task(session)
    service, client, pusher = make_service()
    result = service.push_and_create_pull_request(
        session, workspace="/tmp/workspace", repository="example/repo",
        task_id=task.id, branch=f"ega/task-{task.id}", base="main",
        title="Deliver feature", body="Verified.", actor="delivery-agent", token="short-token",
    )
    assert result["number"] == 42
    assert pusher.called


def test_merge_requires_matching_approval_and_all_evidence(session):
    task = make_task(session)
    service, client, _ = make_service()
    evidence = MergeEvidence(
        verified_head_sha="a" * 40, verified_base_sha="b" * 40,
        required_check_names=("ci",), acceptance_criteria_complete=True,
        blocking_findings=0,
    )
    resource = f"example/repo:pull/42:head/{evidence.verified_head_sha}"
    approval = service.policy.request_approval(
        session, task.id, Capability.MERGE, resource,
        requested_by="agent", reason="All evidence is green", idempotency_key="merge-42",
    )
    service.policy.decide_approval(
        session, approval.approval_id, approved=True,
        decided_by="human", reason="Reviewed and approved",
    )
    result = service.merge_if_eligible(
        session, repository="example/repo", pull_request_number=42,
        task_id=task.id, actor="delivery-service",
        approval_id=approval.approval_id, evidence=evidence,
    )
    assert result["merged"] is True
    assert client.merged


@pytest.mark.parametrize("change", ["head", "base", "checks", "review"])
def test_merge_fails_closed_when_evidence_is_stale_or_incomplete(session, change):
    task = make_task(session)
    service, client, _ = make_service()
    evidence = MergeEvidence(
        verified_head_sha="a" * 40, verified_base_sha="b" * 40,
        required_check_names=("ci",), acceptance_criteria_complete=True,
        blocking_findings=0,
    )
    resource = f"example/repo:pull/42:head/{evidence.verified_head_sha}"
    approval = service.policy.request_approval(
        session, task.id, Capability.MERGE, resource,
        requested_by="agent", reason="Test merge gate", idempotency_key=f"merge-{change}",
    )
    service.policy.decide_approval(
        session, approval.approval_id, approved=True,
        decided_by="human", reason="Approved for test",
    )
    if change == "head":
        client.pr["head"]["sha"] = "d" * 40
    elif change == "base":
        client.pr["base"]["sha"] = "e" * 40
    elif change == "checks":
        client.checks = [{"name": "ci", "status": "completed", "conclusion": "failure"}]
    elif change == "review":
        client.reviews = [{"user": {"login": "reviewer"}, "state": "CHANGES_REQUESTED"}]
    with pytest.raises(ConflictError):
        service.merge_if_eligible(
            session, repository="example/repo", pull_request_number=42,
            task_id=task.id, actor="delivery-service",
            approval_id=approval.approval_id, evidence=evidence,
        )
    assert not client.merged


def test_merge_requires_approval_even_when_ci_and_review_pass(session):
    task = make_task(session)
    service, client, _ = make_service()
    evidence = MergeEvidence(
        verified_head_sha="a" * 40, verified_base_sha="b" * 40,
        required_check_names=("ci",), acceptance_criteria_complete=True,
        blocking_findings=0,
    )
    pending = service.policy.request_approval(
        session, task.id, Capability.MERGE,
        f"example/repo:pull/42:head/{evidence.verified_head_sha}",
        requested_by="agent", reason="Awaiting approval", idempotency_key="pending-merge",
    )
    with pytest.raises(ConflictError):
        service.merge_if_eligible(
            session, repository="example/repo", pull_request_number=42,
            task_id=task.id, actor="delivery-service",
            approval_id=pending.approval_id, evidence=evidence,
        )


def test_push_credentials_are_not_embedded_in_git_arguments():
    captured = {}

    def runner(command, **kwargs):
        captured["command"] = command
        captured["env"] = kwargs["env"]
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    pusher = GitBranchPusher(runner=runner)
    pusher.push("/tmp/workspace", "example/repo", "ega/task-123", "secret-token")
    assert "secret-token" not in " ".join(captured["command"])
    assert "secret-token" not in captured["env"]["GIT_CONFIG_VALUE_0"]
    assert "AUTHORIZATION" in captured["env"]["GIT_CONFIG_VALUE_0"]



def test_delivery_rejects_lost_lease_before_push(session):
    from engineering_guru.persistence.leases import LeaseLostError

    task = make_task(session)

    class Guard:
        lease = SimpleNamespace(task_id=task.id)

        def assert_owned(self):
            raise LeaseLostError("lease expired")

    client = FakeClient()
    pusher = FakePusher()
    service = GitHubDeliveryService(
        client, PolicyEngine(), pusher=pusher, lease_guard=Guard(),
    )
    with pytest.raises(LeaseLostError):
        service.push_and_create_pull_request(
            session, workspace="/tmp/workspace", repository="example/repo",
            task_id=task.id, branch=f"ega/task-{task.id}", base="main",
            title="Deliver feature", body="Verified.", actor="delivery-agent",
            token="short-token",
        )
    assert not pusher.called


def test_open_pull_request_lookup_matches_exact_branch_and_base():
    class Transport:
        def __init__(self):
            self.url = None

        def request(self, method, url, headers, body):
            self.url = url
            payload = [{
                "number": 17, "state": "open", "html_url": "https://github.com/example/repo/pull/17",
                "head": {"ref": "ega/task-task-1"},
                "base": {"ref": "main"},
            }]
            return 200, json.dumps(payload).encode()

    transport = Transport()
    client = GitHubApiClient("token", transport=transport)
    result = client.find_open_pull_request(
        "example/repo", branch="ega/task-task-1", base="main",
    )
    assert result["number"] == 17
    assert "head=example%3Aega%2Ftask-task-1" in transport.url
    assert "base=main" in transport.url


def test_open_pull_request_lookup_rejects_multiple_matches():
    class Transport:
        def request(self, method, url, headers, body):
            payload = [
                {"state": "open", "head": {"ref": "ega/task-task-2"}, "base": {"ref": "main"}},
                {"state": "open", "head": {"ref": "ega/task-task-2"}, "base": {"ref": "main"}},
            ]
            return 200, json.dumps(payload).encode()

    client = GitHubApiClient("token", transport=Transport())
    with pytest.raises(Exception, match="Multiple open pull requests"):
        client.find_open_pull_request(
            "example/repo", branch="ega/task-task-2", base="main",
        )
