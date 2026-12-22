"""Built-in, repository-agnostic runtime for autonomous engineering tasks.

The runtime uses generic repository profiling, bounded source context, structured
model agents, isolated worktrees, operator-allowlisted verification commands, and
policy-governed GitHub PR delivery. It never loads code from a customer repository.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from engineering_guru.agents.contracts import (
    ImplementationProposal,
    RequirementsSpecification,
)
from engineering_guru.agents.implementation import ImplementationAgent
from engineering_guru.agents.requirements_analyst import RequirementsAnalystAgent
from engineering_guru.agents.repository_analyst import RepositoryAnalystAgent
from engineering_guru.agents.verifier import VerificationAgent
from engineering_guru.artifacts.store import FileSystemArtifactStore
from engineering_guru.context.builder import ContextBudget, ContextItem, build_context
from engineering_guru.delivery.github import (
    DeliveryError,
    GitBranchPusher,
    GitHubApiClient,
    GitHubDeliveryService,
)
from engineering_guru.domain.models import TaskData
from engineering_guru.execution.contracts import EnvironmentRequest
from engineering_guru.execution.docker import DockerExecutionProvider
from engineering_guru.execution.profiles import ProjectExecutionProfile, load_project_execution_profiles
from engineering_guru.execution.workspace_runner import WorkspaceExecutionAdapter
from engineering_guru.models.bootstrap import build_model_gateway
from engineering_guru.models.contracts import (
    DataClassification,
    MessageRole,
    ModelMessage,
    ModelRequest,
    ModelRequirements,
)
from engineering_guru.persistence.models import PolicyApprovalRecord
from engineering_guru.policy.engine import PolicyEngine
from engineering_guru.policy.models import ApprovalStatus, Capability
from engineering_guru.repository.analyzer import is_sensitive_path
from engineering_guru.repository.git import GitRepositoryReader
from engineering_guru.repository.models import RepositoryProfile
from engineering_guru.application.services import get_project
from engineering_guru.workflow.pipeline import PipelineServices
from engineering_guru.workflow.runtime import build_pipeline_worker
from engineering_guru.workspaces.manager import WorkspaceError, WorkspaceHandle, WorkspaceManager


class CodeReviewReport(BaseModel):
    """Independent review result; review is evidence-based and cannot run tools."""

    model_config = ConfigDict(frozen=True)
    approved: bool
    findings: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()
    summary: str = Field(min_length=1, max_length=4000)


def _required(name: str, env: Any = None) -> str:
    source = os.environ if env is None else env
    value = source.get(name, "").strip()
    if not value:
        raise ValueError(f"Missing required default-runtime configuration: {name}.")
    if "\n" in value or "\r" in value or "\0" in value:
        raise ValueError(f"Invalid control character in {name}.")
    return value


def _optional(name: str, env: Any = None) -> str | None:
    """Read an optional single-line credential without making non-delivery stages depend on it."""
    source = os.environ if env is None else env
    value = source.get(name, "").strip()
    if any(character in value for character in "\\r\\n\\0"):
        raise ValueError(f"Invalid control character in {name}.")
    return value or None


def _git(
    args: list[str], *, cwd: Path | None = None, timeout: int = 120,
    repository_url: str | None = None, access_token: str | None = None,
) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_OPTIONAL_LOCKS": "0",
        "LANG": "C.UTF-8",
    }
    if access_token:
        from urllib.parse import urlsplit

        if repository_url is None or urlsplit(repository_url).hostname != "github.com":
            raise ValueError("A GitHub read token can only be used with github.com repositories.")
        if any(ord(character) < 32 or ord(character) == 127 for character in access_token):
            raise ValueError("Repository access token contains invalid characters.")
        encoded = base64.b64encode(f"x-access-token:{access_token}".encode()).decode("ascii")
        env.update({
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {encoded}",
        })
    try:
        result = subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never", *args],
            cwd=cwd, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Repository Git operation failed or exceeded its time limit.") from exc
    if result.returncode:
        raise RuntimeError("Repository Git operation failed: " +
                           result.stderr.decode("utf-8", errors="replace")[-1200:])
    return result.stdout.decode("utf-8", errors="replace").strip()


def _repository_name(url: str) -> str:
    from urllib.parse import urlsplit

    safe = GitRepositoryReader._validate_url(url)
    parsed = urlsplit(safe)
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(parts) < 2:
        raise ValueError("Repository URL must identify an owner and repository.")
    owner, name = parts[0], parts[1]
    if name.endswith(".git"):
        name = name[:-4]
    if not owner or not name:
        raise ValueError("Repository URL must identify an owner and repository.")
    return f"{owner}/{name}"


class DefaultRuntime:
    """Create the same generic PipelineServices composition for every project."""

    def __init__(
        self, session_factory: sessionmaker, *, env: dict[str, str] | None = None,
        gateway: object | None = None, repository_reader: object | None = None,
        execution_provider: object | None = None, github_client_factory=None,
        git_pusher=None,
    ) -> None:
        self.sessions = session_factory
        self.env = os.environ if env is None else env
        if gateway is None:
            _registry, gateway = build_model_gateway(self.env)
        self.gateway = gateway
        self.reader = repository_reader or GitRepositoryReader()
        self.github_client_factory = github_client_factory or GitHubApiClient
        self.git_pusher = git_pusher or GitBranchPusher()
        self.analyst = None
        self.requirements_agent = None
        self.implementation_agent = None
        self.verifier = None
        self.review_agent = None
        self.policy = PolicyEngine()
        self.github_token = _optional("GITHUB_TOKEN", self.env)
        self.actor = self.env.get("EGA_POLICY_ACTOR", "engineering-guru-worker").strip()
        self.base_branch = self.env.get("EGA_GITHUB_BASE_BRANCH", "main").strip()
        if not self.actor:
            raise ValueError("EGA_POLICY_ACTOR must not be empty.")
        if not self.base_branch or any(character in self.base_branch for character in "\r\n\0"):
            raise ValueError("EGA_GITHUB_BASE_BRANCH must be a non-empty single-line branch name.")
        self.execution_image = _required("EGA_EXECUTION_IMAGE", self.env)
        EnvironmentRequest(
            task_id="startup-check", workspace_path=Path("."),
            image=self.execution_image,
        )
        self.verification_commands = self._commands(self.env)
        self.project_execution_profiles = load_project_execution_profiles(
            self.env.get("EGA_PROJECT_EXECUTION_PROFILES")
        )
        self.default_execution_profile = ProjectExecutionProfile(
            image=self.execution_image,
            verification_commands=self.verification_commands,
        )
        try:
            model_context_window = int(self.env.get("EGA_MODEL_CONTEXT_WINDOW", "16384"))
        except ValueError as exc:
            raise ValueError("EGA_MODEL_CONTEXT_WINDOW must be a positive integer.") from exc
        if model_context_window < 8192:
            raise ValueError("The default agents require EGA_MODEL_CONTEXT_WINDOW of at least 8192.")
        allowed_images = {self.execution_image, *(profile.image for profile in self.project_execution_profiles.values())}
        self.execution = execution_provider or DockerExecutionProvider(allowed_images=allowed_images)
        self.artifacts = FileSystemArtifactStore(
            self.env.get("EGA_ARTIFACT_DIR", str(Path.home() / ".engineering-guru" / "artifacts"))
        )
        data_dir = Path(self.env.get("EGA_DATA_DIR", Path.home() / ".engineering-guru"))
        self.repository_cache = Path(
            self.env.get("EGA_REPOSITORY_CACHE", str(data_dir / "repositories"))
        ).expanduser().resolve()
        self.repository_cache.mkdir(parents=True, exist_ok=True)
        self.workspaces = WorkspaceManager(
            self.env.get("EGA_WORKSPACE_DIR", str(data_dir / "workspaces")),
            self.env.get("EGA_CHECKPOINT_DIR", str(data_dir / "checkpoints")),
            self.artifacts,
        )
        self.workspace_execution = WorkspaceExecutionAdapter(
            self.workspaces, self.execution, image=self.execution_image,
            max_output_chars=1500,
        )

    def _execution_profile(self, project_id: str) -> ProjectExecutionProfile:
        """Resolve only centrally configured project profiles; unknown IDs use safe defaults."""
        return self.project_execution_profiles.get(project_id, self.default_execution_profile)

    @staticmethod
    def _commands(env: Any = None) -> tuple[tuple[str, ...], ...]:
        raw = _required("EGA_VERIFICATION_COMMANDS", env)
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("EGA_VERIFICATION_COMMANDS must be JSON: an array of argv arrays.") from exc
        if not isinstance(parsed, list) or not parsed or len(parsed) > 4:
            raise ValueError("Configure between one and four operator-approved verification commands.")
        commands: list[tuple[str, ...]] = []
        for command in parsed:
            if (not isinstance(command, list) or not command or len(command) > 128 or
                    any(not isinstance(part, str) or not part.strip() for part in command)):
                raise ValueError("Each verification command must be a non-empty argv array of strings.")
            commands.append(tuple(command))
        return tuple(commands)

    def _agents(self) -> None:
        if self.implementation_agent is not None:
            return
        classification = DataClassification(
            self.env.get("EGA_REPOSITORY_DATA_CLASSIFICATION", "internal").lower()
        )
        self.analyst = RepositoryAnalystAgent(self.gateway, data_classification=classification)
        self.requirements_agent = RequirementsAnalystAgent(
            self.gateway, data_classification=classification,
        )
        self.implementation_agent = ImplementationAgent(
            self.gateway, data_classification=classification,
        )
        self.verifier = VerificationAgent(self.gateway, data_classification=classification)

    def _project_repository(self, task: TaskData) -> tuple[str, Path, RepositoryProfile]:
        with self.sessions() as session:
            project = get_project(session, task.project_id)
        repository = _repository_name(project.repository_url)
        read_token = self.env.get("EGA_GITHUB_READ_TOKEN") or None
        if read_token:
            profile = self.reader.inspect(project.repository_url, access_token=read_token)
        else:
            # Preserve compatibility with injected repository readers that implement
            # the original public-repository inspect(url) contract.
            profile = self.reader.inspect(project.repository_url)
        destination = self.repository_cache / task.project_id
        if not destination.exists():
            _git([
                "clone", "--depth", "1", "--single-branch",
                "--no-tags", "--", project.repository_url, str(destination),
            ], repository_url=project.repository_url, access_token=read_token)
        if destination.is_symlink() or not destination.is_dir():
            raise RuntimeError("Cached repository path is not a safe directory.")
        origin = _git(["remote", "get-url", "origin"], cwd=destination)
        if origin != project.repository_url:
            raise RuntimeError("Cached repository origin does not match the registered project.")
        current = _git(["rev-parse", "HEAD"], cwd=destination)
        if current != profile.commit_sha:
            _git(
                ["fetch", "--depth", "1", "origin", profile.commit_sha],
                cwd=destination, repository_url=project.repository_url, access_token=read_token,
            )
        object_type = _git(["cat-file", "-t", profile.commit_sha], cwd=destination)
        if object_type != "commit":
            raise RuntimeError("Pinned repository profile does not resolve to a commit object.")
        return repository, destination, profile

    def _source_context(self, root: Path, profile: RepositoryProfile) -> str:
        items: list[ContextItem] = []
        total_bytes = 0
        for relative in profile.file_paths:
            if is_sensitive_path(relative):
                continue
            path = root / relative
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                size = path.stat().st_size
                if size > 24_000 or total_bytes + size > 320_000:
                    continue
                content = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if "\0" in content:
                continue
            total_bytes += size
            items.append(ContextItem(
                key=f"source:{relative}", content=f"FILE: {relative}\n{content}",
            ))
        model_window = int(self.env.get("EGA_MODEL_CONTEXT_WINDOW", "16384"))
        total_tokens = min(16_384, model_window)
        if total_tokens < 8192:
            raise ValueError("The configured model context window must be at least 8192 tokens.")
        bundle = build_context(
            items,
            ContextBudget(
                total_tokens=total_tokens,
                output_reserve_tokens=min(2048, total_tokens // 4),
                safety_margin_tokens=min(512, total_tokens // 16),
            ),
        )
        return "\n\n".join(item.content for item in bundle.items)

    def services(self) -> PipelineServices:
        self._agents()

        def implement(task: TaskData, guard: object, context: object) -> dict[str, Any]:
            guard.assert_owned()
            repository, checkout, profile = self._project_repository(task)
            analysis = self.analyst.run(profile, task_id=task.id)
            requirements = self.requirements_agent.run(
                task.objective, analysis, task_id=task.id,
            )
            source_context = self._source_context(checkout, profile)
            if not source_context:
                raise RuntimeError("No safe, bounded source files were available for implementation.")
            if len(requirements.acceptance_criteria) > 8:
                raise ValueError("The default runtime supports at most eight acceptance criteria per task.")
            proposal = self.implementation_agent.run(
                task.objective, requirements, analysis, source_context, task_id=task.id,
            )
            guard.assert_owned()
            try:
                checkpoint = self.workspaces.recover(task.id)
            except WorkspaceError:
                if (self.workspaces.workspace_root / task.id).exists():
                    raise
                workspace = self.workspaces.create(checkout, task.id, base_ref=profile.commit_sha)
                # Persist the clean worktree identity before applying model output.
                self.workspaces.checkpoint(workspace)
                guard.assert_owned()
                self.workspace_execution.apply_proposal(
                    workspace, proposal, idempotent=True,
                )
                guard.assert_owned()
                self.workspaces.checkpoint(workspace)
            else:
                workspace = WorkspaceHandle(
                    task_id=task.id, repository_path=Path(checkpoint.repository_path),
                    workspace_path=Path(checkpoint.workspace_path), branch=checkpoint.branch,
                    base_commit=checkpoint.head_commit,
                )
                # A failed verification sends the task back to IMPLEMENTING.
                # Reapply the new proposal in replay-safe mode so a worker retry
                # cannot duplicate already-applied identical file contents.
                prior_verification = context.previous_results.get("verification")
                if (
                    "implementation" not in context.previous_results
                    or (prior_verification and prior_verification.get("passed") is not True)
                ):
                    guard.assert_owned()
                    self.workspace_execution.apply_proposal(
                        workspace, proposal, idempotent=True,
                    )
                    guard.assert_owned()
                    self.workspaces.checkpoint(workspace)
            result = {
                "repository": repository, "profile_commit": profile.commit_sha,
                "analysis": analysis.model_dump(mode="json"),
                "requirements": requirements.model_dump(mode="json"),
                "proposal": proposal.model_dump(mode="json"),
                "workspace": workspace.model_dump(mode="json"),
            }
            if len(json.dumps(result, separators=(",", ":")).encode("utf-8")) > 20_000:
                raise ValueError("Implementation evidence exceeds the durable stage journal limit.")
            return result

        def verify(task: TaskData, guard: object, context: object) -> dict[str, Any]:
            implementation = context.previous_results.get("implementation")
            if not implementation:
                raise RuntimeError("Verification requires a durable implementation result.")
            proposal = ImplementationProposal.model_validate(implementation["proposal"])
            requirements = RequirementsSpecification.model_validate(implementation["requirements"])
            workspace = WorkspaceHandle.model_validate(implementation["workspace"])
            profile = self._execution_profile(task.project_id)
            commands = self.workspace_execution.verify(
                workspace, task.id, profile.verification_commands, lease_guard=guard,
                image=profile.image, resources=profile.resources,
                command_timeout_seconds=profile.command_timeout_seconds,
            )
            report = self.verifier.run(requirements, proposal, commands, task_id=task.id)
            passed = report.passed and all(item.exit_code == 0 for item in commands)
            result = {
                "passed": passed,
                "report": report.model_dump(mode="json"),
                "commands": [item.model_dump(mode="json") for item in commands],
            }
            if len(json.dumps(result, separators=(",", ":")).encode("utf-8")) > 20_000:
                raise ValueError("Verification evidence exceeds the durable stage journal limit.")
            return result

        def review(task: TaskData, guard: object, context: object) -> dict[str, Any]:
            implementation = context.previous_results.get("implementation")
            verification = context.previous_results.get("verification")
            if not implementation or not verification or verification.get("passed") is not True:
                return {"approved": False, "findings": ["Independent verification did not pass."]}
            guard.assert_owned()
            proposal = ImplementationProposal.model_validate(implementation["proposal"])
            requirements = RequirementsSpecification.model_validate(implementation["requirements"])
            workspace = WorkspaceHandle.model_validate(implementation["workspace"])
            diff = _git(["diff", "--no-ext-diff", "--no-textconv", "HEAD"], cwd=workspace.workspace_path)
            if len(diff) > 80_000:
                diff = diff[:80_000] + "\n[diff truncated]"
            request = ModelRequest(
                request_id=str(uuid4()), task_id=task.id, purpose="independent_code_review",
                messages=(
                    ModelMessage(
                        role=MessageRole.SYSTEM,
                        content=(
                            "You are an independent senior code reviewer. Review the proposed changes "
                            "and verification evidence. Look for correctness, security, maintainability, "
                            "regressions, missing edge cases, and test gaps. Do not claim to run tools. "
                            "Do not approve if verification failed or material risks remain. Return only "
                            "JSON matching CodeReviewReport."
                        ),
                    ),
                    ModelMessage(
                        role=MessageRole.USER,
                        content=(
                            f"Objective: {task.objective}\nRequirements: {requirements.model_dump_json()}\n"
                            f"Proposal: {proposal.model_dump_json()}\nVerification: "
                            f"{json.dumps(verification, sort_keys=True)}\nDiff:\n{diff}"
                        ),
                    ),
                ),
                requirements=ModelRequirements(
                    minimum_context_tokens=8192, structured_output=True,
                    data_classification=DataClassification(
                        self.env.get("EGA_REPOSITORY_DATA_CLASSIFICATION", "internal").lower()
                    ),
                ),
                temperature=0.0, response_schema_name="CodeReviewReport",
            )
            response, _record = self.gateway.invoke(request)
            report = self.gateway.validate_structured_response(response, CodeReviewReport)
            approved = report.approved and not report.findings and verification.get("passed") is True
            return {
                "approved": approved, "summary": report.summary,
                "findings": list(report.findings), "risks": list(report.risks),
            }

        def delivery_authorized(task: TaskData, guard: object) -> bool:
            guard.assert_owned()
            with self.sessions() as session:
                project = get_project(session, task.project_id)
                repository = _repository_name(project.repository_url)
                resource = f"{repository}:task/{task.id}:pull-request"
                approval = session.scalar(
                    select(PolicyApprovalRecord)
                    .where(
                        PolicyApprovalRecord.task_id == task.id,
                        PolicyApprovalRecord.capability == Capability.PULL_REQUEST_DELIVERY.value,
                        PolicyApprovalRecord.resource == resource,
                        PolicyApprovalRecord.status == ApprovalStatus.APPROVED.value,
                    )
                    .order_by(PolicyApprovalRecord.decided_at.desc())
                )
                if approval is None:
                    return False
                decision = self.policy.authorize(
                    session, task.id, Capability.PULL_REQUEST_DELIVERY, resource,
                    actor=self.actor, approval_id=approval.id,
                )
                return decision.allowed

        def deliver(task: TaskData, guard: object, context: object) -> dict[str, Any]:
            implementation = context.previous_results.get("implementation")
            if not implementation:
                raise RuntimeError("Delivery requires a durable implementation result.")
            workspace = WorkspaceHandle.model_validate(implementation["workspace"])
            repository = implementation["repository"]
            guard.assert_owned()
            if not self.github_token:
                raise ValueError(
                    "GITHUB_TOKEN is required only when approved pull-request delivery begins."
                )
            client = self.github_client_factory(self.github_token)
            service = GitHubDeliveryService(
                client, self.policy, pusher=self.git_pusher, lease_guard=guard,
            )
            existing = client.find_open_pull_request(
                repository, branch=workspace.branch, base=self.base_branch,
            )
            if existing is not None:
                return {
                    "repository": repository, "branch": workspace.branch,
                    "pull_request_number": existing.get("number"),
                    "pull_request_url": existing.get("html_url"),
                    "reconciled": True,
                }
            try:
                with self.sessions() as session:
                    result = service.push_and_create_pull_request(
                        session, workspace=str(workspace.workspace_path),
                        repository=repository, task_id=task.id, branch=workspace.branch,
                        base=self.base_branch, title=f"Engineering Guru: {task.objective[:180]}",
                        body=(
                            "## Summary\\n\\nAutomated implementation proposal.\\n\\n"
                            f"{implementation['proposal']['summary']}\\n\\n"
                            "## Verification\\n\\n"
                            "Verification commands and independent review passed in the Engineering Guru pipeline."
                        ),
                        actor=self.actor, token=self.github_token,
                    )
            except DeliveryError:
                # GitHub may have created the PR even when the client timed out.
                reconciled = client.find_open_pull_request(
                    repository, branch=workspace.branch, base=self.base_branch,
                )
                if reconciled is None:
                    raise
                result = reconciled
            return {
                "repository": repository, "branch": workspace.branch,
                "pull_request_number": result.get("number"),
                "pull_request_url": result.get("html_url"),
            }

        return PipelineServices(implement, verify, review, deliver, delivery_authorized)


def build_default_worker(
    session_factory: sessionmaker, config: object, **runtime_kwargs: Any,
):
    """Build the built-in worker; configuration errors fail before polling begins.

    Optional dependency overrides are intended for deterministic integration tests
    and controlled deployments. The CLI uses the production defaults.
    """
    runtime = DefaultRuntime(session_factory, **runtime_kwargs)
    return build_pipeline_worker(session_factory, runtime.services(), config)
