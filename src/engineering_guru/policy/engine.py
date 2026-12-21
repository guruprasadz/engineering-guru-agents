"""Deterministic least-privilege policy evaluation and approval persistence."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from engineering_guru.domain.errors import ConflictError, NotFoundError
from engineering_guru.persistence.models import (
    PolicyApprovalRecord,
    PolicyDecisionRecord,
    TaskRecord,
)
from engineering_guru.policy.models import (
    ApprovalDecision,
    ApprovalStatus,
    AuthorizationDecision,
    Capability,
    PolicyEffect,
)


_POLICY_VERSION = "2026-12-21.1"
_DEFAULT_EFFECTS = {
    Capability.REPOSITORY_READ: PolicyEffect.ALLOW,
    Capability.WORKSPACE_WRITE: PolicyEffect.ALLOW,
    Capability.COMMAND_EXECUTE: PolicyEffect.ALLOW,
    Capability.DEPENDENCY_INSTALL: PolicyEffect.ALLOW,
    Capability.BRANCH_CREATE: PolicyEffect.ALLOW,
    Capability.PULL_REQUEST_CREATE: PolicyEffect.ALLOW,
    Capability.PULL_REQUEST_DELIVERY: PolicyEffect.REQUIRE_APPROVAL,
    Capability.MERGE: PolicyEffect.REQUIRE_APPROVAL,
    Capability.CI_MODIFY: PolicyEffect.REQUIRE_APPROVAL,
    Capability.REPOSITORY_SETTINGS_MODIFY: PolicyEffect.DENY,
    Capability.SECRET_READ: PolicyEffect.DENY,
    Capability.PRODUCTION_DEPLOY: PolicyEffect.DENY,
}


class PolicyEngine:
    """Evaluates capabilities; it never trusts model output as authorization."""

    def __init__(self, *, approval_ttl: timedelta = timedelta(hours=24)) -> None:
        if approval_ttl <= timedelta(0):
            raise ValueError("approval_ttl must be positive")
        self._approval_ttl = approval_ttl

    def request_approval(
        self,
        session: Session,
        task_id: str,
        capability: Capability,
        resource: str,
        *,
        requested_by: str,
        reason: str,
        idempotency_key: str,
    ) -> ApprovalDecision:
        self._validate_identity(requested_by)
        if not resource.strip() or not reason.strip() or not idempotency_key.strip():
            raise ValueError("resource, reason, and idempotency_key are required")
        if session.get(TaskRecord, task_id) is None:
            raise NotFoundError(f"Task {task_id} was not found.")
        existing = session.scalar(select(PolicyApprovalRecord).where(
            PolicyApprovalRecord.task_id == task_id,
            PolicyApprovalRecord.idempotency_key == idempotency_key,
        ))
        if existing is not None:
            expected = (capability.value, resource, requested_by, reason)
            actual = (existing.capability, existing.resource, existing.requested_by, existing.request_reason)
            if expected != actual:
                raise ConflictError("Approval idempotency key was reused with different content.")
            return self._approval_data(existing)
        effect = _DEFAULT_EFFECTS[capability]
        if effect != PolicyEffect.REQUIRE_APPROVAL:
            raise ConflictError(f"{capability.value} does not support approval requests under current policy.")
        record = PolicyApprovalRecord(
            id=str(uuid4()), task_id=task_id, capability=capability.value,
            resource=resource, requested_by=requested_by, request_reason=reason,
            status=ApprovalStatus.PENDING.value,
            expires_at=datetime.now(timezone.utc) + self._approval_ttl,
            idempotency_key=idempotency_key,
        )
        session.add(record)
        session.commit()
        session.refresh(record)
        return self._approval_data(record)

    def decide_approval(
        self,
        session: Session,
        approval_id: str,
        *,
        approved: bool,
        decided_by: str,
        reason: str,
    ) -> ApprovalDecision:
        self._validate_identity(decided_by)
        if not reason.strip():
            raise ValueError("A decision reason is required.")
        record = session.get(PolicyApprovalRecord, approval_id)
        if record is None:
            raise NotFoundError(f"Approval {approval_id} was not found.")
        now = datetime.now(timezone.utc)
        if record.status != ApprovalStatus.PENDING.value:
            raise ConflictError(f"Approval is already {record.status}.")
        expires_at = self._as_aware(record.expires_at)
        if expires_at <= now:
            record.status = ApprovalStatus.EXPIRED.value
            session.commit()
            raise ConflictError("Approval has expired.")
        if decided_by == record.requested_by:
            raise ConflictError("The requester cannot approve their own request.")
        record.status = ApprovalStatus.APPROVED.value if approved else ApprovalStatus.REJECTED.value
        record.decided_by = decided_by
        record.decision_reason = reason
        record.decided_at = now
        session.commit()
        session.refresh(record)
        return self._approval_data(record)

    def authorize(
        self,
        session: Session,
        task_id: str,
        capability: Capability,
        resource: str,
        *,
        actor: str,
        approval_id: str | None = None,
    ) -> AuthorizationDecision:
        self._validate_identity(actor)
        if session.get(TaskRecord, task_id) is None:
            raise NotFoundError(f"Task {task_id} was not found.")
        effect = _DEFAULT_EFFECTS[capability]
        approval: PolicyApprovalRecord | None = None
        reason = f"Default policy {effect.value} for {capability.value}."
        allowed = effect == PolicyEffect.ALLOW
        if effect == PolicyEffect.REQUIRE_APPROVAL:
            allowed = False
            if approval_id:
                approval = session.get(PolicyApprovalRecord, approval_id)
                if approval is None:
                    raise NotFoundError(f"Approval {approval_id} was not found.")
                if approval.task_id != task_id or approval.capability != capability.value or approval.resource != resource:
                    reason = "Approval does not match task, capability, and resource."
                elif approval.status != ApprovalStatus.APPROVED.value:
                    reason = f"Approval status is {approval.status}, not approved."
                elif self._as_aware(approval.expires_at) <= datetime.now(timezone.utc):
                    approval.status = ApprovalStatus.EXPIRED.value
                    reason = "Approval has expired."
                elif approval.requested_by == actor:
                    reason = "Requester cannot exercise their own approval."
                else:
                    allowed = True
                    reason = f"Approved by {approval.decided_by}: {approval.decision_reason}"
        elif effect == PolicyEffect.DENY:
            reason = f"Capability {capability.value} is explicitly denied by default policy."
        decision = AuthorizationDecision(
            allowed=allowed, capability=capability, effect=effect, reason=reason,
            policy_version=_POLICY_VERSION,
            approval_id=approval.id if approval and allowed else None,
        )
        session.add(PolicyDecisionRecord(
            id=str(uuid4()), task_id=task_id, capability=capability.value,
            resource=resource, actor=actor, allowed=allowed, effect=effect.value,
            reason=reason, policy_version=_POLICY_VERSION,
            approval_id=approval.id if approval and allowed else None,
            created_at=datetime.now(timezone.utc),
        ))
        session.commit()
        return decision

    @staticmethod
    def _validate_identity(identity: str) -> None:
        if not identity.strip() or len(identity) > 120:
            raise ValueError("actor identity must contain 1 to 120 characters")

    @staticmethod
    def _as_aware(value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

    @classmethod
    def _approval_data(cls, record: PolicyApprovalRecord) -> ApprovalDecision:
        return ApprovalDecision(
            approval_id=record.id, task_id=record.task_id,
            capability=Capability(record.capability), resource=record.resource,
            requested_by=record.requested_by, status=ApprovalStatus(record.status),
            decided_by=record.decided_by, decision_reason=record.decision_reason,
            expires_at=cls._as_aware(record.expires_at),
        )
