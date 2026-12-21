"""Command-line interface. Business logic lives in application services."""

import argparse
import json
import os
import sys
from pathlib import Path

from engineering_guru.application.services import (
    create_project, create_task, get_project, get_task, list_projects, transition_task,
)
from engineering_guru.domain.errors import EngineeringGuruError
from engineering_guru.domain.models import StateTransition, TaskState
from engineering_guru.health import run_diagnostics
from engineering_guru.observability.telemetry import configure_logging
from engineering_guru.persistence.database import (
    create_database_engine, create_session_factory, initialize_database,
)
from engineering_guru.repository.git import GitRepositoryReader, RepositoryInspectionError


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
    return parser


def _serialize(value):
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value


def main() -> None:
    args = _parser().parse_args()
    configure_logging()
    engine = create_database_engine()
    try:
        initialize_database(engine)
        factory = create_session_factory(engine)
        if args.command == "diagnostics":
            artifact_root = Path(os.environ.get(
                "EGA_ARTIFACT_DIR", Path.home() / ".engineering-guru" / "artifacts"
            ))
            result = run_diagnostics(
                engine, artifact_root=artifact_root, require_docker=args.require_docker,
            )
            print(json.dumps(_serialize(result), indent=2))
            if result.status != "healthy":
                raise SystemExit(1)
            return
        with factory() as session:
            if args.command == "project" and args.project_command == "create":
                result = create_project(session, args.name, args.repository)
            elif args.command == "project" and args.project_command == "list":
                result = list_projects(session)
            elif args.command == "project" and args.project_command == "inspect":
                project = get_project(session, args.project_id)
                result = GitRepositoryReader().inspect(project.repository_url)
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
    except (EngineeringGuruError, RepositoryInspectionError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
