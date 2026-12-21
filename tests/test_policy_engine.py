"""Least-privilege policy and approval lifecycle tests."""

import pytest
from sqlalchemy import select

from engineering_guru.application.services import create_project, create_task
from engineering_guru.domain.errors import ConflictError
from engineering_guru.persistence.database import Base, create_database_engine, create_session_factory
from engineering_guru.persistence.models import PolicyDecisionRecord
from engineering_guru.policy.engine import PolicyEngine
from engineering_guru.policy.models import ApprovalStatus, Capability, PolicyEffect


@pytest.fixture
def session():
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory() as db:
        yield db
    engine.dispose()


def make_task(session):
    project = create_project(session, "policy-test", "https://github.com/example/repo")
    return create_task(session, project.id, "Change a protected workflow")


def test_default_allow_is_audited(session):
    task = make_task(session)
    decision = PolicyEngine().authorize(
        session, task.id, Capability.REPOSITORY_READ, "repo:example/repo", actor="agent"
    )
    assert decision.allowed is True
    assert decision.effect == PolicyEffect.ALLOW
    audit = session.scalar(select(PolicyDecisionRecord).where(
        PolicyDecisionRecord.task_id == task.id
    ))
    assert audit.actor == "agent"
    assert audit.allowed is True


def test_dangerous_capabilities_are_denied_and_cannot_be_overridden(session):
    task = make_task(session)
    engine = PolicyEngine()
    decision = engine.authorize(
        session, task.id, Capability.PRODUCTION_DEPLOY, "production", actor="operator"
    )
    assert decision.allowed is False
    assert decision.effect == PolicyEffect.DENY
    with pytest.raises(ConflictError):
        engine.request_approval(
            session, task.id, Capability.PRODUCTION_DEPLOY, "production",
            requested_by="agent", reason="Deploy", idempotency_key="deploy-1",
        )


def test_approval_is_bound_to_task_capability_and_exact_resource(session):
    task = make_task(session)
    engine = PolicyEngine()
    request = engine.request_approval(
        session, task.id, Capability.MERGE, "repo:example/repo#branch",
        requested_by="agent", reason="Merge validated work", idempotency_key="merge-1",
    )
    assert request.status == ApprovalStatus.PENDING
    assert not engine.authorize(
        session, task.id, Capability.MERGE, "repo:example/repo#other",
        actor="release-manager", approval_id=request.approval_id,
    ).allowed
    assert not engine.authorize(
        session, task.id, Capability.MERGE, "repo:example/repo#branch",
        actor="release-manager", approval_id=request.approval_id,
    ).allowed


def test_requester_cannot_approve_own_request(session):
    task = make_task(session)
    engine = PolicyEngine()
    request = engine.request_approval(
        session, task.id, Capability.CI_MODIFY, "repo:example/repo/.github",
        requested_by="requester", reason="Update CI", idempotency_key="ci-1",
    )
    with pytest.raises(ConflictError):
        engine.decide_approval(
            session, request.approval_id, approved=True,
            decided_by="requester", reason="Self approval",
        )


def test_approved_request_allows_only_another_actor(session):
    task = make_task(session)
    engine = PolicyEngine()
    request = engine.request_approval(
        session, task.id, Capability.MERGE, "repo:example/repo#feature",
        requested_by="agent", reason="Merge reviewed change", idempotency_key="merge-2",
    )
    approved = engine.decide_approval(
        session, request.approval_id, approved=True,
        decided_by="human-reviewer", reason="CI and review checks passed",
    )
    assert approved.status == ApprovalStatus.APPROVED
    assert engine.authorize(
        session, task.id, Capability.MERGE, "repo:example/repo#feature",
        actor="release-service", approval_id=request.approval_id,
    ).allowed
    assert not engine.authorize(
        session, task.id, Capability.MERGE, "repo:example/repo#feature",
        actor="agent", approval_id=request.approval_id,
    ).allowed


def test_approval_request_idempotency_and_reuse_conflict(session):
    task = make_task(session)
    engine = PolicyEngine()
    args = dict(
        task_id=task.id, capability=Capability.MERGE, resource="repo:example/repo#feature",
        requested_by="agent", reason="Merge", idempotency_key="same",
    )
    first = engine.request_approval(session, **args)
    second = engine.request_approval(session, **args)
    assert first.approval_id == second.approval_id
    with pytest.raises(ConflictError):
        engine.request_approval(
            session, **{**args, "resource": "repo:example/repo#other"}
        )


def test_approval_decision_is_immutable(session):
    task = make_task(session)
    engine = PolicyEngine()
    request = engine.request_approval(
        session, task.id, Capability.MERGE, "repo:example/repo#feature",
        requested_by="agent", reason="Merge", idempotency_key="merge-immutable",
    )
    engine.decide_approval(
        session, request.approval_id, approved=False,
        decided_by="reviewer", reason="Blocking findings",
    )
    with pytest.raises(ConflictError):
        engine.decide_approval(
            session, request.approval_id, approved=True,
            decided_by="reviewer", reason="Changed mind",
        )


def test_pull_request_delivery_requires_durable_human_approval(session):
    task = make_task(session)
    engine = PolicyEngine()
    resource = f"example/repo:task/{task.id}:pull-request"
    request = engine.request_approval(
        session, task.id, Capability.PULL_REQUEST_DELIVERY, resource,
        requested_by="engineering-guru-worker", reason="Deliver independently reviewed changes",
        idempotency_key=f"delivery:{task.id}",
    )
    assert not engine.authorize(
        session, task.id, Capability.PULL_REQUEST_DELIVERY, resource,
        actor="engineering-guru-worker", approval_id=request.approval_id,
    ).allowed
    engine.decide_approval(
        session, request.approval_id, approved=True,
        decided_by="human-reviewer", reason="Reviewed the delivery request",
    )
    assert engine.authorize(
        session, task.id, Capability.PULL_REQUEST_DELIVERY, resource,
        actor="engineering-guru-worker", approval_id=request.approval_id,
    ).allowed
