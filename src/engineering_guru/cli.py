"""Command-line interface. Business logic lives in application services."""

import argparse
import importlib
import json
import os
import signal
import sys
from datetime import timedelta
from pathlib import Path

from engineering_guru.application.services import (
    create_project, create_task, get_project, get_task, list_projects, transition_task,
    save_repository_profile, get_repository_profile, list_repository_profiles,
)
from engineering_guru.domain.errors import EngineeringGuruError
from engineering_guru.domain.models import StateTransition, TaskState
from engineering_guru.health import run_diagnostics
from engineering_guru.observability.telemetry import configure_logging
from engineering_guru.persistence.database import (
    create_database_engine, create_session_factory, initialize_database,
)
from engineering_guru.repository.git import GitRepositoryReader, RepositoryInspectionError
from engineering_guru.security.github_oauth import GitHubOAuthError
from engineering_guru.workflow.worker import WorkerConfig, WorkerRuntime


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ega", description="Engineering Guru Agents")
    commands = parser.add_subparsers(dest="command", required=True)

    project = commands.add_parser("project", help="Manage registered projects")
    project_commands = project.add_subparsers(dest="project_command", required=True)
    project_create = project_commands.add_parser("create", help="Register a repository")
    project_create.add_argument("--name", required=True)
    project_create.add_argument("--repository", required=True)
    project_commands.add_parser("list", help="List registered projects")
    project_inspect = project_commands.add_parser("inspect", help="Inspect a registered repository")
    project_inspect.add_argument("project_id")
    project_history = project_commands.add_parser("profile-history", help="List pinned repository profile versions")
    project_history.add_argument("project_id")
    project_profile = project_commands.add_parser("profile", help="Read a stored repository profile")
    project_profile.add_argument("project_id")
    project_profile.add_argument("--commit")

    auth = commands.add_parser("auth", help="Authenticate a human operator with GitHub OAuth")
    auth_commands = auth.add_subparsers(dest="auth_command", required=True)
    auth_commands.add_parser("login", help="Sign in with GitHub OAuth")
    auth_commands.add_parser("logout", help="Remove the stored GitHub OAuth session")
    auth_commands.add_parser("whoami", help="Verify the current GitHub identity")

    policy = commands.add_parser("policy", help="Manage explicit policy approvals")
    policy_commands = policy.add_subparsers(dest="policy_command", required=True)
    approval_request = policy_commands.add_parser("approval-request", help="Request approval for PR delivery")
    approval_request.add_argument("--task-id", required=True)
    approval_request.add_argument("--reason", required=True)
    approval_decide = policy_commands.add_parser("approval-decide", help="Approve or reject a policy request")
    approval_decide.add_argument("--approval-id", required=True)
    approval_decide.add_argument("--decision", choices=["approve", "reject"], required=True)
    approval_decide.add_argument("--reason", required=True)

    diagnostics = commands.add_parser("diagnostics", help="Check local runtime dependencies")
    diagnostics.add_argument("--require-docker", action="store_true")

    task = commands.add_parser("task", help="Manage engineering tasks")
    task_commands = task.add_subparsers(dest="task_command", required=True)
    task_create = task_commands.add_parser("create", help="Create a task")
    task_create.add_argument("--project-id", required=True)
    task_create.add_argument("--objective", required=True)
    task_show = task_commands.add_parser("show", help="Show task status")
    task_show.add_argument("task_id")
    task_transition = task_commands.add_parser("transition", help="Apply a validated state transition")
    task_transition.add_argument("task_id")
    task_transition.add_argument("--to", required=True, choices=[state.value for state in TaskState])
    task_transition.add_argument("--reason", required=True)
    task_transition.add_argument("--expected-version", type=int, required=True)
    task_transition.add_argument("--from-state", required=True, choices=[state.value for state in TaskState])

    worker = commands.add_parser("worker", help="Run the lease-aware task worker")
    worker_mode = worker.add_mutually_exclusive_group()
    worker_mode.add_argument(
        "--handler", default=os.environ.get("EGA_WORKER_HANDLER"),
        help="Legacy task handler as package.module:function",
    )
    worker_mode.add_argument(
        "--pipeline-services-factory", default=os.environ.get("EGA_PIPELINE_SERVICES_FACTORY"),
        help="Operator factory returning PipelineServices (package.module:factory)",
    )
    worker.add_argument("--worker-id", default=os.environ.get("EGA_WORKER_ID"))
    worker.add_argument("--once", action="store_true", help="Claim and process one batch, then exit")
    worker.add_argument("--poll-interval", type=float, default=2.0)
    worker.add_argument("--lease-ttl", type=float, default=90.0)
    worker.add_argument("--heartbeat-interval", type=float, default=20.0)
    worker.add_argument("--max-concurrency", type=int, default=2)
    worker.add_argument("--batch-size", type=int, default=8)
    worker.add_argument("--max-attempts", type=int, default=3)
    worker.add_argument("--retry-backoff", type=float, default=30.0)
    return parser


def _serialize(value):
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value


def _load_worker_handler(specification: str):
    if not specification or ":" not in specification:
        raise ValueError("Worker requires --handler package.module:callable.")
    module_name, attribute = specification.split(":", 1)
    if not module_name or not attribute or "." in attribute:
        raise ValueError("Worker handler must use package.module:callable syntax.")
    module = importlib.import_module(module_name)
    handler = getattr(module, attribute, None)
    if not callable(handler):
        raise ValueError("Configured worker handler is not callable.")
    return handler


def main() -> None:
    args = _parser().parse_args()
    configure_logging()
    engine = create_database_engine()
    try:
        initialize_database(engine)
        factory = create_session_factory(engine)
        if args.command == "auth":
            from engineering_guru.security.github_oauth import login, logout, current_identity
            if args.auth_command == "login":
                result = login()
            elif args.auth_command == "logout":
                logout()
                result = {"status": "logged_out"}
            else:
                result = current_identity()
            print(json.dumps(result, indent=2))
            return
        if args.command == "worker":
            config_values = {
                "lease_ttl": timedelta(seconds=args.lease_ttl),
                "heartbeat_interval": timedelta(seconds=args.heartbeat_interval),
                "poll_interval_seconds": args.poll_interval,
                "max_concurrency": args.max_concurrency,
                "batch_size": args.batch_size,
                "max_attempts": args.max_attempts,
                "retry_backoff_seconds": args.retry_backoff,
            }
            config = (
                WorkerConfig(worker_id=args.worker_id, **config_values)
                if args.worker_id else WorkerConfig(
                    worker_id=f"ega-{__import__('uuid').uuid4().hex[:12]}", **config_values
                )
            )
            if args.pipeline_services_factory:
                from engineering_guru.workflow.runtime import (
                    build_pipeline_worker, load_pipeline_services,
                )
                services = load_pipeline_services(args.pipeline_services_factory)
                runtime = build_pipeline_worker(factory, services, config)
            elif args.handler:
                handler = _load_worker_handler(args.handler)
                runtime = WorkerRuntime(factory, handler, config)
            else:
                from engineering_guru.workflow.default_runtime import build_default_worker
                runtime = build_default_worker(factory, config)
            signal.signal(signal.SIGINT, lambda *_: runtime.stop())
            signal.signal(signal.SIGTERM, lambda *_: runtime.stop())
            if args.once:
                print(json.dumps(runtime.run_once().__dict__, indent=2))
            else:
                runtime.run_forever()
            return
        if args.command == "policy":
            from engineering_guru.security.github_oauth import current_identity
            identity = current_identity()
            from urllib.parse import urlsplit
            from engineering_guru.policy.engine import PolicyEngine
            from engineering_guru.policy.models import Capability
            with factory() as session:
                policy_engine = PolicyEngine()
                if args.policy_command == "approval-request":
                    task = get_task(session, args.task_id)
                    project = get_project(session, task.project_id)
                    safe_url = GitRepositoryReader._validate_url(project.repository_url)
                    parts = [part for part in urlsplit(safe_url).path.strip("/").split("/") if part]
                    if len(parts) < 2:
                        raise ValueError("Repository URL must identify owner and repository.")
                    repository = parts[0] + "/" + parts[1].removesuffix(".git")
                    result = policy_engine.request_approval(
                        session, task.id, Capability.PULL_REQUEST_DELIVERY,
                        f"{repository}:task/{task.id}:pull-request",
                        requested_by=identity["login"], reason=args.reason,
                        idempotency_key=f"pull-request-delivery:{task.id}",
                    )
                else:
                    result = policy_engine.decide_approval(
                        session, args.approval_id, approved=args.decision == "approve",
                        decided_by=identity["login"], reason=args.reason,
                    )
            print(json.dumps(_serialize(result), indent=2))
            return
        if args.command == "diagnostics":
            artifact_root = Path(os.environ.get(
                "EGA_ARTIFACT_DIR", Path.home() / ".engineering-guru" / "artifacts"
            ))
            result = run_diagnostics(
                engine, artifact_root=artifact_root, require_docker=args.require_docker,
                execution_image=os.environ.get("EGA_EXECUTION_IMAGE") or None,
            )
            print(json.dumps(_serialize(result), indent=2))
            if result.status != "healthy":
                raise SystemExit(1)
            return
        with factory() as session:
            if args.command == "project" and args.project_command == "create":
                profile = GitRepositoryReader().inspect(
                    args.repository, access_token=os.environ.get("EGA_GITHUB_READ_TOKEN") or None,
                )
                project = create_project(session, args.name, args.repository)
                stored = save_repository_profile(session, project.id, profile)
                result = {"project": project, "profile": profile, "profile_version_id": stored.id}
            elif args.command == "project" and args.project_command == "list":
                result = list_projects(session)
            elif args.command == "project" and args.project_command == "inspect":
                project = get_project(session, args.project_id)
                profile = GitRepositoryReader().inspect(
                    project.repository_url, access_token=os.environ.get("EGA_GITHUB_READ_TOKEN") or None,
                )
                stored = save_repository_profile(session, project.id, profile)
                result = {"profile": profile, "profile_version_id": stored.id, "created_at": stored.created_at}
            elif args.command == "project" and args.project_command == "profile-history":
                result = list_repository_profiles(session, args.project_id)
            elif args.command == "project" and args.project_command == "profile":
                result = get_repository_profile(session, args.project_id, args.commit)
            elif args.command == "task" and args.task_command == "create":
                result = create_task(session, args.project_id, args.objective)
            elif args.command == "task" and args.task_command == "show":
                result = get_task(session, args.task_id)
            elif args.command == "task" and args.task_command == "transition":
                result = transition_task(session, StateTransition(
                    task_id=args.task_id,
                    from_state=TaskState(args.from_state),
                    to_state=TaskState(args.to),
                    expected_version=args.expected_version,
                    reason=args.reason,
                ))
            else:
                raise RuntimeError("Unsupported command.")
        print(json.dumps(_serialize(result), indent=2))
    except (EngineeringGuruError, RepositoryInspectionError, GitHubOAuthError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
