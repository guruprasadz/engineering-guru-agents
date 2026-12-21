# Phase 3: Executable Foundation

- **Status:** Initial implementation
- **Scope:** Local CLI, project/task domain contracts, SQLite persistence, and deterministic task transitions.

## Delivered vertical slice

The first executable path is:

1. Register a repository as a project.
2. Create a task for that project.
3. Persist the task in SQLite.
4. Read its current status.
5. Apply a validated state transition using an expected state version.

The initial state is RECEIVED at version 0. Each successful transition increments the version and writes a state event in the same database transaction.

## Deliberate limitations

- No model calls or agent execution.
- No repository cloning or source revision pinning yet.
- No Docker execution provider.
- No GitHub delivery.
- The initial database bootstrap uses SQLAlchemy metadata creation. Alembic migrations are the next persistence hardening step before evolving the schema.
- The CLI is an adapter over application services. A future HTTP API must call the same use cases.

## Local development

Install the package and development dependencies:

    python -m venv .venv
    source .venv/bin/activate
    pip install -e ".[dev]"

Run tests:

    pytest

Create a project:

    ega project create --name portfolio-simulator --repository https://github.com/owner/repository

Create a task using the returned project ID:

    ega task create --project-id PROJECT_ID --objective "Add a health endpoint"

Inspect a task:

    ega task show TASK_ID

Move a task from RECEIVED to DISCOVERY:

    ega task transition TASK_ID --from-state RECEIVED --to DISCOVERY --expected-version 0 --reason "Start repository discovery"

The default database is stored under ~/.engineering-guru/engineering-guru.db. Override it with EGA_DATABASE_URL or EGA_DATA_DIR.

## Validation goals

- Application use cases can be tested without a CLI process.
- SQLite persists projects, tasks, and state events.
- Invalid transitions and stale versions are rejected.
- Task state and its transition event commit atomically.
