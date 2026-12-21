# System Architecture Overview

**Status:** Proposed architecture. Technology-specific choices are deferred to ADRs.

## Goals

The platform accepts engineering objectives, inspects repositories, plans changes, coordinates specialist roles, executes code in isolated environments, independently verifies results, and delivers traceable changes. It must support durable workflows, local/cloud execution, multiple model providers, policy-governed autonomy, and a CLI with a future web interface using the same application services.

## Architectural style

Start with a **modular monolith control plane** and a separately managed execution plane. The control plane owns decisions and durable state. The execution plane runs repository code and build scripts, which are treated as untrusted workloads.

Do not begin with microservices, Kafka, Kubernetes, or a dynamic agent marketplace. Preserve module boundaries and introduce distributed infrastructure only when measured requirements justify it.

## Logical architecture

~~~mermaid
flowchart TB
  CLI[CLI] --> APP[Application Services]
  WEB[Future Web UI] -. same services .-> APP
  APP --> ORCH[Workflow Orchestrator]
  ORCH --> DB[(Workflow State)]
  ORCH --> POLICY[Policy Engine]
  ORCH --> ROUTER[Model Router]
  ORCH --> COORD[Agent Coordinator]
  COORD --> AGENTS[Specialist Roles]
  AGENTS --> ROUTER
  AGENTS --> TG[Tool Gateway]
  TG --> POLICY
  TG --> EXEC[Execution Provider]
  EXEC --> LOCAL[Local Docker]
  EXEC --> CLOUD[Cloud Runtime]
  EXEC --> ART[Artifact Store]
  APP --> GIT[Git / Hosting Adapter]
  GIT --> GH[Git Hosting]
  ORCH --> AUDIT[(Audit Events)]
~~~

Boxes represent logical responsibilities, not mandatory processes.

## Trust boundaries

1. **Client:** submits commands and displays results. No workflow logic.
2. **Application:** validates requests and caller/project permissions.
3. **Control plane:** owns orchestration, workflow state, model routing, policy, approvals, and audit.
4. **Agent:** performs scoped reasoning and returns typed artifacts. No durable task ownership or broad credentials.
5. **Tool/execution:** validates requests and runs repository operations in isolated workspaces.
6. **External providers:** model APIs, Git hosting, artifact storage, and cloud runtimes are accessed through adapters.

## Component responsibilities

| Component | Responsibility |
|---|---|
| Application services | Shared use cases for CLI and web |
| Orchestrator | State transitions, scheduling, retries, recovery |
| Planner | Requirements, acceptance criteria, dependency graph |
| Agent coordinator | Context assembly, role invocation, contract validation |
| Model router | Capability-based provider/model selection |
| Policy engine | Allow, deny, constrain, or require approval |
| Repository intelligence | Revision-bound repository profile |
| Tool gateway | Validate, authorize, dispatch tool calls |
| Execution provider | Provision workspaces and run commands |
| Git adapter | Branch, commit, push, PR operations |
| State store | Projects, tasks, plans, events, approvals |
| Artifact store | Logs, diffs, reports, generated outputs |

## End-to-end request flow

1. User submits an objective for a registered project.
2. Application validates the request and pins the target Git revision.
3. Orchestrator creates the task and persists its initial state.
4. Repository analyst creates a profile for the pinned revision.
5. Requirements and planning roles produce acceptance criteria, implementation plan, and verification plan.
6. Policy checks proposed actions; task becomes ready or waits for clarification/approval.
7. Specialist roles execute through coordinator and model router.
8. Implementation modifies a task-scoped workspace.
9. Verification independently evaluates acceptance criteria.
10. Reviewer inspects diff and evidence. Blocking findings trigger bounded repair or block the task.
11. Delivery creates a branch/PR when policy permits.
12. Orchestrator records outcome and evidence.

## Deployment topology

### Initial local topology

CLI and control plane run on the developer workstation. SQLite stores metadata. Git worktrees isolate changes. Docker runs repository commands. Local artifact storage persists logs outside containers. Model and Git APIs are accessed through adapters.

The Docker daemon is privileged infrastructure. Never mount its socket into task containers or expose it to agent-generated commands.

### Future cloud topology

A hosted control plane uses PostgreSQL. Separate workers execute tasks in isolated environments. Object storage holds artifacts. Worker leases and heartbeats support recovery. Credentials are short-lived and task-scoped. Network egress is policy-controlled.

Design interfaces for this topology now, but implement local execution first.

## Data ownership

The state store owns project/task metadata, plans, state transitions, approvals, policy decisions, model execution metadata, and artifact references. The artifact store owns large logs, diffs, reports, and binary outputs. Git remains authoritative for source history and branch content.

## Cross-cutting requirements

- Idempotency or reconciliation for task creation and external side effects.
- Optimistic concurrency or leases to prevent conflicting task workers.
- Correlation IDs across model calls, tools, events, and artifacts.
- Secret redaction from prompts, command output, logs, and artifacts.
- Cancellation that stops work but preserves evidence.
- Versioned agent contracts, policies, and persisted event schemas.
- Reproducibility through pinned commits, model/agent versions, tool versions, and execution image digests.

## Deferred architecture decisions

Workflow framework, persistence schema/migrations, agent runtime, model routing/fallback semantics, Docker hardening and microVM criteria, GitHub CLI/API approach, and event/outbox design are resolved through ADRs in the next phase.
