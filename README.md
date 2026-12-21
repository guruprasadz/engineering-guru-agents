# Engineering Guru Agents

A model-agnostic, autonomous software engineering platform that understands repositories, plans engineering work, implements changes, verifies them independently, and delivers them through controlled Git workflows.

## Product principles
- Repository-first discovery and planning.
- Independent verification and evidence-based completion.
- Durable workflow state outside execution containers.
- Least privilege and policy-governed autonomy.
- Docker-isolated execution with explicit security limitations.
- Model-provider independence and capability-based routing.
- Auditable delivery and incremental evolution.

## Documentation
- [Product vision](docs/vision/product-vision.md)
- [Engineering principles](docs/vision/engineering-principles.md)
- [System architecture overview](docs/architecture/system-overview.md)
- [Control plane and agent architecture](docs/architecture/control-plane-and-agents.md)
- [Workflow lifecycle and execution runtime](docs/architecture/workflow-and-execution.md)
- [Phase 3 executable foundation](docs/implementation/phase-3-foundation.md)

### Architecture decision records
- [ADR-001: Python modular monolith](docs/decisions/ADR-001-application-architecture.md)
- [ADR-002: Deterministic agent orchestration](docs/decisions/ADR-002-agent-orchestration.md)
- [ADR-003: Workflow persistence](docs/decisions/ADR-003-workflow-persistence.md)
- [ADR-004: Model-provider abstraction](docs/decisions/ADR-004-model-provider-abstraction.md)
- [ADR-005: Docker-first execution isolation](docs/decisions/ADR-005-execution-isolation.md)
- [ADR-006: Git and autonomous delivery](docs/decisions/ADR-006-git-and-autonomous-delivery.md)

## Getting started

Requirements: Python 3.11 or newer.

    python -m venv .venv
    source .venv/bin/activate
    pip install -e ".[dev]"
    pytest

The CLI applies Alembic migrations automatically before handling a command. The default SQLite database is stored at ~/.engineering-guru/engineering-guru.db. Set EGA_DATABASE_URL or EGA_DATA_DIR to use another location.

Register a repository:

    ega project create --name my-project --repository https://github.com/owner/repository

Create a task with the project ID returned by the previous command:

    ega task create --project-id PROJECT_ID --objective "Add a health endpoint"

Inspect task state:

    ega task show TASK_ID

## Development approach
Development proceeds through small, independently reviewable phases. Each phase defines scope, decisions, acceptance criteria, and validation before implementation. Documentation describes proposed design; implementation status is stated separately.

## Status
The executable foundation supports project registration, task creation, task status retrieval, and validated state transitions. Agent execution, repository inspection, Docker isolation, and GitHub delivery are not implemented yet.
