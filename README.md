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
- [Phase 3.1 migrations and CI](docs/implementation/phase-3-1-migrations-and-ci.md)
- [Phase 4 repository intelligence](docs/implementation/phase-4-repository-intelligence.md)
- [Phase 5 model-provider abstraction](docs/implementation/phase-5-model-provider-abstraction.md)
- [Phase 6 analysis agents](docs/implementation/phase-6-analysis-agents.md)
- [Phase 7 isolated execution provider](docs/implementation/phase-7-execution-provider.md)
- [Phase 8 durable artifacts and context assembly](docs/implementation/phase-8-artifacts-and-context.md)
- [Phase 9 Git workspaces and execution recovery](docs/implementation/phase-9-workspace-recovery.md)
- [Phase 10 implementation and verification agents](docs/implementation/phase-10-implementation-and-verification-agents.md)
- [Phase 11 persistent task journal and orchestrator](docs/implementation/phase-11-task-journal-and-orchestrator.md)
- [Phase 12 policy engine and human approvals](docs/implementation/phase-12-policy-and-approvals.md)
- [Phase 13 GitHub delivery](docs/implementation/phase-13-github-delivery.md)
- [Phase 14 end-to-end integration and evaluation](docs/implementation/phase-14-e2e-evaluation.md)
- [Phase 15 operational hardening and runbooks](docs/implementation/phase-15-operational-hardening.md)
- [Phase 16 durable worker leases and ownership fencing](docs/implementation/phase-16-worker-leases.md)
- [Phase 17 lease-aware worker runtime](docs/implementation/phase-17-lease-aware-workers.md)\n- [Phase 18 autonomous engineering pipeline](docs/implementation/phase-18-autonomous-engineering-pipeline.md)\n- [Phase 19 production pipeline composition](docs/implementation/phase-19-production-pipeline-composition.md)
- [Phase 20 OpenAI-compatible model provider](docs/implementation/phase-20-openai-compatible-provider.md)
- [Phase 21 workspace execution integration](docs/implementation/phase-21-workspace-execution-integration.md)
- [Phases 22–25 review, delivery, integration testing, and operations](docs/implementation/phases-22-25-production-readiness.md)
- [Phase 26 generic default runtime and provider bootstrap](docs/implementation/phase-26-generic-default-runtime.md)\n- [Phase 27 GitHub OAuth operator identity](docs/implementation/phase-27-github-oauth-operator-identity.md)
- [Phase 28 private GitHub repository access](docs/implementation/phase-28-private-github-repositories.md)
- [Phase 29 versioned repository profiles](docs/implementation/phase-29-versioned-repository-profiles.md)
- [OpenAI first-run guide](docs/guides/openai-first-run.md)

### Architecture decision records
- [ADR-001: Python modular monolith](docs/decisions/ADR-001-application-architecture.md)
- [ADR-002: Deterministic agent orchestration](docs/decisions/ADR-002-agent-orchestration.md)
- [ADR-003: Workflow persistence](docs/decisions/ADR-003-workflow-persistence.md)
- [ADR-004: Model-provider abstraction](docs/decisions/ADR-004-model-provider-abstraction.md)
- [ADR-005: Docker-first execution isolation](docs/decisions/ADR-005-execution-isolation.md)
- [ADR-006: Git and autonomous delivery](docs/decisions/ADR-006-git-and-autonomous-delivery.md)

## Getting started

Requirements: Python 3.11 or newer.

For a complete, copy-and-run setup using an actual OpenAI API key, Docker execution,
repository registration, task-state progression, and the first worker run, follow the
[OpenAI first-run guide](docs/guides/openai-first-run.md).

    python -m venv .venv
    source .venv/bin/activate
    pip install -e ".[dev]"
    pytest

The CLI applies Alembic migrations automatically before handling a command. The default SQLite database is stored at ~/.engineering-guru/engineering-guru.db. Set EGA_DATABASE_URL or EGA_DATA_DIR to use another location.

Register a repository:

    ega project create --name my-project --repository https://github.com/owner/repository

Project creation performs initial read-only repository profiling and returns both
the project identifier and the pinned profile. It does not execute repository
scripts. Inspect or refresh the profile later with:



    ega project inspect PROJECT_ID
    ega project profile PROJECT_ID
    ega project profile-history PROJECT_ID

Inspection is read-only. It pins the profile to a Git commit and does not run repository scripts, builds, tests, or package hooks. The first version supports public HTTPS repositories hosted on GitHub, GitLab, and Bitbucket.

Create a task with the project ID returned by the registration command:

    ega task create --project-id PROJECT_ID --objective "Add a health endpoint"

Inspect task state:

    ega task show TASK_ID

After the task reaches READY through the validated state-transition workflow,
the built-in generic worker can process it without a repository-specific factory:

    ega worker

The default worker requires provider metadata, a digest-pinned execution image,
and an operator-approved verification command allowlist. A GitHub delivery token
is optional until a separately approved pull request is ready to be created.
Pull-request delivery remains blocked until a separate task-bound policy
approval is requested and approved by a different operator.

## Development approach
Development proceeds through small, independently reviewable phases. Each phase defines scope, decisions, acceptance criteria, and validation before implementation. Documentation describes proposed design; implementation status is stated separately.

## Status
The executable foundation supports project registration, read-only repository inspection, task creation, task status retrieval, validated state transitions, provider-neutral model routing/invocation contracts, structured repository/requirements analysis agents, and a first Docker-backed execution provider. The platform now includes a content-addressed local artifact store and deterministic bounded context assembly. Phase 11 adds an append-only task event journal, durable checkpoint events, idempotent event recording, and deterministic workflow recovery snapshots. Phase 9 adds task-scoped Git worktrees and durable local checkpoint manifests. Phase 10 adds proposal-only implementation and independent evidence-assessment agents; neither agent can directly mutate a repository or execute commands. Phase 12 adds a deterministic capability policy, task/resource-bound human approvals, and an authorization audit log. Phase 13 adds a policy-gated GitHub delivery adapter for branch pushes, pull requests, CI/review evidence, and approval-gated merges. Phase 14 adds cross-component recovery-to-delivery integration coverage and an immutable benchmark/evaluation harness. Phase 15 adds structured JSON logging, credential redaction, bounded-cardinality metrics, readiness diagnostics, backup/restore guidance, and operational incident runbooks. Phase 16 adds durable task leases with owner heartbeats, expiry takeover, and monotonically increasing fencing tokens so stale workers cannot renew or release a successor's lease. Phase 17 adds a bounded-concurrency polling worker, lease heartbeats, process-unique ownership, retry backoff, graceful shutdown, and lease checks at execution, workspace, and delivery boundaries. Phase 18 adds a resumable implementation-to-delivery pipeline with durable stage outputs, bounded verification correction, independent review, and a separate human delivery-approval gate. Phase 19 adds the production composition root and CLI adapter for operator-supplied pipeline service integrations; concrete provider credentials and service adapters remain operator-managed.


Check local runtime readiness:

    ega diagnostics
    ega diagnostics --require-docker

The diagnostics command checks database connectivity and artifact-store write/read integrity. With `--require-docker`, it also checks daemon reachability and, when `EGA_EXECUTION_IMAGE` is set, verifies that the configured digest-pinned image is already present locally. It never pulls or executes an image.
