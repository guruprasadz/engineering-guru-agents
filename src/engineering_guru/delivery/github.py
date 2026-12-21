"""GitHub REST and Git push adapters with explicit policy checks."""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from engineering_guru.domain.errors import ConflictError
from engineering_guru.policy.engine import PolicyEngine
from engineering_guru.policy.models import Capability


class DeliveryError(RuntimeError):
    """A remote delivery operation failed or could not be reconciled."""


class HttpTransport(Protocol):
    def request(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> tuple[int, bytes]:
        """Perform one bounded HTTP request."""


class UrllibTransport:
    """Small stdlib HTTP transport; credentials are never included in URLs."""

    def __init__(self, timeout_seconds: int = 20, max_response_bytes: int = 2_000_000) -> None:
        if timeout_seconds <= 0 or max_response_bytes <= 0:
            raise ValueError("HTTP limits must be positive")
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes

    def request(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> tuple[int, bytes]:
        request = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                data = response.read(self.max_response_bytes + 1)
                if len(data) > self.max_response_bytes:
                    raise DeliveryError("GitHub response exceeded the configured size limit.")
                return response.status, data
        except HTTPError as exc:
            detail = exc.read(4000).decode("utf-8", errors="replace")
            raise DeliveryError(f"GitHub API returned HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise DeliveryError("GitHub API request failed; remote state must be reconciled before retry.") from exc


class GitHubApiClient:
    """Narrow GitHub API client for pull-request delivery and merge evidence."""

    API_ROOT = "https://api.github.com"

    def __init__(self, token: str, *, transport: HttpTransport | None = None) -> None:
        if not token.strip() or "\n" in token or "\r" in token:
            raise ValueError("A non-empty single-line GitHub token is required")
        self._token = token
        self._transport = transport or UrllibTransport()

    @staticmethod
    def _repository(repository: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Repository must use owner/name format")
        return repository

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        if not path.startswith("/repos/") or ".." in path:
            raise ValueError("Invalid GitHub API path")
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "engineering-guru-agents",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        _, raw = self._transport.request(method, self.API_ROOT + path, headers, body)
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise DeliveryError("GitHub returned an invalid JSON response.") from exc

    def create_pull_request(self, repository: str, *, head: str, base: str, title: str, body: str) -> dict[str, Any]:
        repo = self._repository(repository)
        return self._request("POST", f"/repos/{repo}/pulls", {
            "head": head, "base": base, "title": title, "body": body,
        })

    def find_open_pull_request(
        self, repository: str, *, branch: str, base: str,
    ) -> dict[str, Any] | None:
        """Find the unique open PR for an exact task branch/base pair.

        This is used to reconcile a timeout after GitHub may have accepted a
        create request. It never treats a similarly named branch as equivalent.
        """
        from urllib.parse import urlencode

        repo = self._repository(repository)
        if not re.fullmatch(r"ega/task-[A-Za-z0-9._-]{1,128}", branch):
            raise ValueError("Branch name is outside the task branch namespace")
        if not base or any(character in base for character in "\\r\\n\\0"):
            raise ValueError("Base branch must be a non-empty single-line value")
        owner = repo.split("/", 1)[0]
        query = urlencode({
            "state": "open", "head": f"{owner}:{branch}", "base": base,
            "per_page": "100",
        })
        result = self._request("GET", f"/repos/{repo}/pulls?{query}")
        if not isinstance(result, list):
            raise DeliveryError("GitHub returned an invalid pull-request listing.")
        matches = [
            item for item in result
            if item.get("state") == "open"
            and item.get("head", {}).get("ref") == branch
            and item.get("base", {}).get("ref") == base
        ]
        if len(matches) > 1:
            raise DeliveryError("Multiple open pull requests match the same task branch and base.")
        return matches[0] if matches else None

    def get_pull_request(self, repository: str, number: int) -> dict[str, Any]:
        repo = self._repository(repository)
        if number <= 0:
            raise ValueError("Pull request number must be positive")
        return self._request("GET", f"/repos/{repo}/pulls/{number}")

    def list_check_runs(self, repository: str, ref: str) -> list[dict[str, Any]]:
        repo = self._repository(repository)
        if not re.fullmatch(r"[0-9a-f]{40}", ref):
            raise ValueError("Check-run ref must be a full commit SHA")
        result = self._request("GET", f"/repos/{repo}/commits/{ref}/check-runs")
        return result.get("check_runs", [])

    def list_reviews(self, repository: str, number: int) -> list[dict[str, Any]]:
        repo = self._repository(repository)
        if number <= 0:
            raise ValueError("Pull request number must be positive")
        return self._request("GET", f"/repos/{repo}/pulls/{number}/reviews")

    def merge_pull_request(self, repository: str, number: int, *, expected_head_sha: str) -> dict[str, Any]:
        repo = self._repository(repository)
        if number <= 0 or not re.fullmatch(r"[0-9a-f]{40}", expected_head_sha):
            raise ValueError("Invalid merge identity")
        return self._request("PUT", f"/repos/{repo}/pulls/{number}/merge", {
            "sha": expected_head_sha, "merge_method": "squash",
        })


@dataclass(frozen=True)
class GitPushResult:
    repository: str
    branch: str
    remote_url: str


class GitBranchPusher:
    """Pushes a local branch with a short-lived token injected only in process env."""

    def __init__(self, *, runner=subprocess.run, timeout_seconds: int = 90) -> None:
        self._runner = runner
        self.timeout_seconds = timeout_seconds

    def push(self, workspace: str, repository: str, branch: str, token: str) -> GitPushResult:
        if not token.strip() or "\n" in token or "\r" in token:
            raise ValueError("A non-empty single-line GitHub token is required")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Repository must use owner/name format")
        if not re.fullmatch(r"ega/task-[A-Za-z0-9._-]{1,128}", branch):
            raise ValueError("Branch name is outside the task branch namespace")
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", "/tmp"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.extraheader",
            "GIT_CONFIG_VALUE_0": "AUTHORIZATION: basic " + base64.b64encode(
                f"x-access-token:{token}".encode()
            ).decode("ascii"),
        }
        command = [
            "git", "-c", "core.hooksPath=/dev/null",
            "-c", "protocol.file.allow=never", "-C", workspace,
            "push", "--porcelain", "origin", f"HEAD:refs/heads/{branch}",
        ]
        try:
            result = self._runner(
                command, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=self.timeout_seconds, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DeliveryError("Git push failed or timed out; inspect remote branch before retry.") from exc
        if result.returncode != 0:
            raise DeliveryError("Git push was rejected; inspect remote state before retry.")
        return GitPushResult(repository, branch, f"https://github.com/{repository}.git")


class MergeEvidence(BaseModel):
    model_config = ConfigDict(frozen=True)

    verified_head_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    verified_base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    required_check_names: tuple[str, ...] = ()
    acceptance_criteria_complete: bool
    blocking_findings: int = Field(ge=0)


class GitHubDeliveryService:
    """Performs policy-authorized branch/PR delivery and evidence-gated merging."""

    def __init__(
        self,
        client: GitHubApiClient,
        policy: PolicyEngine,
        *,
        pusher: GitBranchPusher | None = None,
        lease_guard=None,
    ) -> None:
        self.client = client
        self.policy = policy
        self.pusher = pusher or GitBranchPusher()
        self.lease_guard = lease_guard

    def _assert_lease(self, task_id: str) -> None:
        if self.lease_guard is not None:
            if self.lease_guard.lease.task_id != task_id:
                raise ConflictError("Delivery operation belongs to a different task lease.")
            self.lease_guard.assert_owned()

    def push_and_create_pull_request(
        self,
        session: Session,
        *,
        workspace: str,
        repository: str,
        task_id: str,
        branch: str,
        base: str,
        title: str,
        body: str,
        actor: str,
        token: str,
    ) -> dict[str, Any]:
        self._assert_lease(task_id)
        resource = f"{repository}:{branch}"
        push_decision = self.policy.authorize(
            session, task_id, Capability.BRANCH_CREATE, resource, actor=actor,
        )
        if not push_decision.allowed:
            raise ConflictError(push_decision.reason)
        self._assert_lease(task_id)
        self.pusher.push(workspace, repository, branch, token)
        pr_decision = self.policy.authorize(
            session, task_id, Capability.PULL_REQUEST_CREATE, resource, actor=actor,
        )
        if not pr_decision.allowed:
            raise ConflictError(pr_decision.reason)
        self._assert_lease(task_id)
        try:
            return self.client.create_pull_request(
                repository, head=branch, base=base, title=title, body=body,
            )
        except DeliveryError:
            # A timeout may occur after GitHub created the PR. Caller must reconcile
            # by querying open PRs for this exact head/base before attempting again.
            raise

    def merge_if_eligible(
        self,
        session: Session,
        *,
        repository: str,
        pull_request_number: int,
        task_id: str,
        actor: str,
        approval_id: str,
        evidence: MergeEvidence,
    ) -> dict[str, Any]:
        self._assert_lease(task_id)
        pr = self.client.get_pull_request(repository, pull_request_number)
        head = pr.get("head", {})
        base = pr.get("base", {})
        if pr.get("state") != "open":
            raise ConflictError("Pull request is not open.")
        if head.get("sha") != evidence.verified_head_sha:
            raise ConflictError("Pull request head differs from the independently verified commit.")
        if base.get("sha") != evidence.verified_base_sha:
            raise ConflictError("Base branch advanced; rebase and re-run verification.")
        if not evidence.acceptance_criteria_complete or evidence.blocking_findings:
            raise ConflictError("Acceptance evidence is incomplete or blocking findings remain.")
        checks = self.client.list_check_runs(repository, evidence.verified_head_sha)
        by_name = {item.get("name"): item for item in checks}
        if any(
            name not in by_name
            or by_name[name].get("status") != "completed"
            or by_name[name].get("conclusion") != "success"
            for name in evidence.required_check_names
        ):
            raise ConflictError("One or more required CI checks have not passed.")
        reviews = self.client.list_reviews(repository, pull_request_number)
        latest_by_user: dict[str, str] = {}
        for review in reviews:
            user = review.get("user", {}).get("login")
            state = review.get("state")
            if user and state in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
                latest_by_user[user] = state
        if any(state == "CHANGES_REQUESTED" for state in latest_by_user.values()):
            raise ConflictError("A blocking change request remains on the pull request.")
        if not any(state == "APPROVED" for state in latest_by_user.values()):
            raise ConflictError("At least one current approving review is required.")
        resource = f"{repository}:pull/{pull_request_number}:head/{evidence.verified_head_sha}"
        decision = self.policy.authorize(
            session, task_id, Capability.MERGE, resource,
            actor=actor, approval_id=approval_id,
        )
        if not decision.allowed:
            raise ConflictError(decision.reason)
        self._assert_lease(task_id)
        result = self.client.merge_pull_request(
            repository, pull_request_number,
            expected_head_sha=evidence.verified_head_sha,
        )
        if not result.get("merged"):
            raise DeliveryError("GitHub did not confirm the pull request merge.")
        return result
