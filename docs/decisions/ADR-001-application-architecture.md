# ADR-001: Python Modular Monolith for the Application and Control Plane

- **Status:** Proposed
- **Date:** 2026-12-21
- **Decision owners:** Project maintainers

## Context

The platform needs a CLI first, with a web interface later. Both clients must use the same application services. The control plane owns workflow state, policy decisions, model routing, approvals, and audit records. Repository commands and build scripts must execute outside the control-plane process.

The initial product is being developed by a small team. Operational simplicity and fast iteration matter more than independent service deployment. At the same time, module boundaries must be strong enough to support future worker processes and cloud execution.

## Decision

Build the application and control plane as a **Python modular monolith**.

Use a single installable Python package with explicit domain-oriented modules. Keep the initial runtime in one deployable process, but do not allow modules to bypass one another's public interfaces for convenience.

Proposed top-level boundaries:

| Module | Owns |
|---|---|
| `application` | Use cases, request validation, application-level authorization |
| `projects` | Project registration and repository configuration |
| `tasks` | Task definitions, work items, task queries |
| `workflow` | State machine, transitions, scheduling, retries, cancellation |
| `agents` | Role contracts, coordinator, context assembly |
| `models` | Model capability requests, provider adapters, routing |
| `policy` | Policy evaluation, capabilities, approvals |
| `tools` | Tool gateway and normalized tool requests |
| `execution` | Execution-provider contract and Docker implementation |
| `gitops` | Git worktrees, Git hosting adapter, delivery |
| `artifacts` | Artifact metadata, storage interface, redaction |
| `persistence` | Database mappings, repositories, migrations, transactions |
| `audit` | Append-oriented audit records and queries |
| `cli` | CLI commands and presentation only |

The CLI calls application use cases. A future web/API adapter will call those same use cases. Domain modules must not import CLI or web presentation code.

Use typed request/response objects at module boundaries. Use Pydantic for external and persisted contract validation where runtime validation is required; keep domain rules explicit in domain services rather than hiding them in serialization models.

Use dependency injection at composition roots. Domain and application code depend on protocols; infrastructure adapters implement those protocols. Avoid a global service locator.

## Dependency rules

1. Domain modules must not depend on infrastructure adapters.
2. Application services coordinate domain operations and ports.
3. Infrastructure implements ports for persistence, models, execution, Git hosting, and artifact storage.
4. The CLI is an adapter and contains no workflow or policy logic.
5. Only the workflow orchestrator may commit workflow state transitions.
6. Agent code cannot import database sessions or write task state directly.
7. Repository code and build commands never execute inside the control-plane process.

## Alternatives considered

### Microservices from the beginning

Rejected. They add network failure modes, deployment overhead, distributed tracing requirements, and schema coordination before independent scaling or team ownership requires them.

### A single flat Python application

Rejected. It is initially simple but allows accidental coupling between workflow, policy, agents, and infrastructure. This would make later extraction and security review difficult.

### Separate CLI and web backends

Rejected. They would duplicate use cases and risk inconsistent authorization and workflow behavior.

## Consequences

### Positive

- One deployable unit is straightforward to develop, test, and run locally.
- Shared application services prevent CLI/web behavior drift.
- Explicit ports allow infrastructure replacement without changing domain logic.
- Module boundaries provide a practical path to separate workers or services later.

### Costs and constraints

- The team must enforce import boundaries and avoid convenience shortcuts.
- A modular monolith does not itself provide process isolation; execution isolation remains a separate requirement.
- Module extraction will require explicit contracts and operational work if independent scaling becomes necessary.

## Revisit when

Reconsider process separation only when measured workload, security isolation, deployment cadence, availability, or team ownership justifies it. Do not split modules into services solely because they exist as separate packages.
