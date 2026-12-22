"""Typed policy and approval contracts."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Capability(StrEnum):
    REPOSITORY_READ = "repository.read"
    WORKSPACE_WRITE = "workspace.write"
    COMMAND_EXECUTE = "command.execute"
    DEPENDENCY_INSTALL = "dependency.install"
    BRANCH_CREATE = "github.branch.create"
    PULL_REQUEST_CREATE = "github.pull_request.create"
    PULL_REQUEST_DELIVERY = "github.pull_request.deliver"
    MERGE = "github.merge"
    CI_MODIFY = "ci.modify"
    REPOSITORY_SETTINGS_MODIFY = "repository.settings.modify"
    SECRET_READ = "secret.read"
    PRODUCTION_DEPLOY = "production.deploy"


class PolicyEffect(StrEnum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    approval_id: str
    task_id: str
    capability: Capability
    resource: str = Field(min_length=1, max_length=2048)
    requested_by: str
    status: ApprovalStatus
    decided_by: str | None = None
    decision_reason: str | None = None
    expires_at: datetime


class AuthorizationDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    allowed: bool
    capability: Capability
    effect: PolicyEffect
    reason: str
    policy_version: str
    approval_id: str | None = None
