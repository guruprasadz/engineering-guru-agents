"""Exercise the same default runtime against unrelated local repositories."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy.orm import sessionmaker

from engineering_guru.application.services import (
    create_project, create_task, get_task, transition_task,
)
from engineering_guru.domain.models import StateTransition, TaskState
from engineering_guru.execution.contracts import (
    CommandResult, EnvironmentHandle, EnvironmentInspection, EnvironmentStatus,
)
from engineering_guru.models.contracts import ModelResponse
from engineering_guru.persistence.database import Base, create_database_engine
from engineering_guru.policy.engine import PolicyEngine
from engineering_guru.policy.models import ApprovalStatus, Capability
from engineering_guru.repository.models import RepositoryProfile
from engineering_guru.workflow.default_runtime import build_default_worker
from engineering_guru.workflow.worker import WorkerConfig


class FakeGateway:
    def __init__(self, proposals):
        self.proposals = proposals
        self.requests = []

    def invoke(self, request):
        self.requests.append(request)
        if request.purpose == "repository_analysis":
            payload = {"summary": "A small service repository"}
        elif request.purpose == "requirements_analysis":
            payload = {
                "objective": "Implement a deterministic answer function",
                "acceptance_criteria": [{
                    "criterion_id": "AC-001",
                    "statement": "The answer function returns the expected value",
                    "verification_method": "Run the configured test command",
                }],
            }
        elif request.purpose == "implementation_proposal":
            payload = self.proposals[request.task_id]
        elif request.purpose == "independent_verification":
            payload = {
                "passed": True,
                "criterion_results": [{
                    "criterion_id": "AC-001", "passed": True,
                    "evidence": "The configured command completed successfully.",
                }],
                "findings": [], "residual_risks": [],
            }
        elif request.purpose == "independent_code_review":
            payload = {
                "approved": True, "findings": [], "risks": [],
                "summary": "The change is minimal and consistent with the supplied context.",
            }
        else:
            raise AssertionError(f"Unexpected model purpose: {request.purpose}")
        return ModelResponse(content=json.dumps(payload)), object()

    @staticmethod
    def validate_structured_response(response, schema):
        return schema.model_validate_json(response.content)


class FakeReader:
    def __init__(self, profiles):
        self.profiles = profiles

    def inspect(self, repository_url):
        return self.profiles[repository_url]


class FakeExecution:
    def create_environment(self, request):
        return EnvironmentHandle(
            environment_id="a" * 64, task_id=request.task_id, image=request.image,
        )

    def inspect_environment(self, handle):
        return EnvironmentInspection(
            environment_id=handle.environment_id, status=EnvironmentStatus.RUNNING,
        )

    def execute_command(self, handle, request):
        return CommandResult(
            argv=request.argv, exit_code=0, stdout="1 passed", stderr="",
            duration_seconds=0.01,
        )

    def cancel_environment(self, handle):
        return None

    def destroy_environment(self, handle):
        return None


class FakeGitHub:
    def __init__(self):
        self.created = []

    def find_open_pull_request(self, repository, *, branch, base):
        return None

    def create_pull_request(self, repository, *, head, base, title, body):
        result = {
            "number": len(self.created) + 1,
            "html_url": f"https://github.com/{repository}/pull/{len(self.created) + 1}",
        }
        self.created.append((repository, head, base, result))
        return result


class FakePusher:
    def __init__(self):
        self.pushed = []

    def push(self, workspace, repository, branch, token):
        self.pushed.append((workspace, repository, branch))
        return SimpleNamespace(repository=repository, branch=branch)


class Guard:
    def __init__(self, task_id):
        self.lease = SimpleNamespace(task_id=task_id)

    def assert_owned(self):
        return None


def _make_repository(path: Path, url: str, source_path: str, source: str) -> RepositoryProfile:
    path.mkdir(parents=True)
    (path / "README.md").write_text("Generic service fixture\n", encoding="utf-8")
    source_file = path / source_path
    source_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.write_text(source, encoding="utf-8")
    subprocess.run(["git", "init", "-b", "main"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "ega-test@example.invalid"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "EGA Test"], cwd=path, check=True)
    subprocess.run(["git", "add", "."], cwd=path, check=True)
    subprocess.run(["git", "commit", "-m", "fixture"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", url], cwd=path, check=True)
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=path, check=True, capture_output=True, text=True,
    ).stdout.strip()
    return RepositoryProfile(
        repository_url=url, commit_sha=commit,
        languages=["Python" if source_path.endswith(".py") else "Java"],
        frameworks=[], package_managers=[], root_files=["README.md"],
        file_paths=["README.md", source_path], inspected_file_count=2,
        analyzed_file_count=2, recommended_commands=[], warnings=[],
    )


def _ready_task(session, name, url):
    project = create_project(session, name, url)
    task = create_task(session, project.id, "Implement a deterministic answer function")
    transitions = [
        (TaskState.RECEIVED, TaskState.DISCOVERY),
        (TaskState.DISCOVERY, TaskState.SPECIFICATION),
        (TaskState.SPECIFICATION, TaskState.PLANNING),
        (TaskState.PLANNING, TaskState.READY),
    ]
    for source, target in transitions:
        task = transition_task(
            session,
            StateTransition(
                task_id=task.id, from_state=source, to_state=target,
                expected_version=task.state_version, reason="Fixture setup",
            ),
        )
    return task


def test_default_runtime_processes_two_unrelated_repositories(tmp_path):
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    cache = tmp_path / "repositories"
    cache.mkdir()
    fixtures = [
        ("python-service", "https://github.com/example/python-service", "src/app.py",
         "def answer():\\n    return 0\\n", "def answer():\\n    return 42\\n"),
        ("java-service", "https://github.com/example/java-service", "src/Main.java",
         "class Main { static int answer() { return 0; } }\\n",
         "class Main { static int answer() { return 42; } }\\n"),
    ]
    profiles = {}
    proposals = {}
    tasks = []
    task_urls = {}
    with sessions() as session:
        for name, url, source_path, original, changed in fixtures:
            task = _ready_task(session, name, url)
            repository_path = cache / task.project_id
            profiles[url] = _make_repository(repository_path, url, source_path, original)
            proposals[task.id] = {
                "summary": f"Implement answer in {name}",
                "changes": [{
                    "path": source_path, "kind": "update", "content": changed,
                    "rationale": "Implement the requested deterministic behavior.",
                }],
                "test_plan": ["operator-approved verification command"],
                "risks": [],
            }
            tasks.append(task)
            task_urls[task.id] = url

    github = FakeGitHub()
    pusher = FakePusher()
    env = {
        "EGA_EXECUTION_IMAGE": "python@sha256:" + "b" * 64,
        "EGA_VERIFICATION_COMMANDS": '[["pytest", "-q"]]',
        "GITHUB_TOKEN": "test-github-token",
        "EGA_REPOSITORY_CACHE": str(cache),
        "EGA_ARTIFACT_DIR": str(tmp_path / "artifacts"),
        "EGA_WORKSPACE_DIR": str(tmp_path / "workspaces"),
        "EGA_CHECKPOINT_DIR": str(tmp_path / "checkpoints"),
        "EGA_POLICY_ACTOR": "ega-delivery-service",
    }
    worker = build_default_worker(
        sessions, WorkerConfig(worker_id="default-runtime-e2e"),
        env=env, gateway=FakeGateway(proposals), repository_reader=FakeReader(profiles),
        execution_provider=FakeExecution(),
        github_client_factory=lambda _token: github, git_pusher=pusher,
    )

    for task in tasks:
        worker.handler(task, Guard(task.id))
        with sessions() as session:
            assert get_task(session, task.id).state == TaskState.REVIEWING

    policy = PolicyEngine()
    for task in tasks:
        # The policy resource is repository-qualified, matching the runtime.
        repository = task_urls[task.id].removeprefix("https://github.com/")
        resource = f"{repository}:task/{task.id}:pull-request"
        with sessions() as session:
            request = policy.request_approval(
                session, task.id, Capability.PULL_REQUEST_DELIVERY, resource,
                requested_by="engineering-operator", reason="Approve reviewed delivery",
                idempotency_key=f"delivery:{task.id}",
            )
            approved = policy.decide_approval(
                session, request.approval_id, approved=True,
                decided_by="release-approver", reason="Approval granted after review",
            )
            assert approved.status == ApprovalStatus.APPROVED
            current = get_task(session, task.id)
        assert worker.handler._pipeline._services.delivery_authorized(current, Guard(task.id))
        worker.handler(current, Guard(task.id))
        with sessions() as session:
            assert get_task(session, task.id).state == TaskState.COMPLETED

    assert len(pusher.pushed) == 2
    assert len(github.created) == 2
    engine.dispose()
