# Workflow Lifecycle and Execution Runtime

## Workflow state machine

~~~mermaid
stateDiagram-v2
  [*] --> RECEIVED
  RECEIVED --> DISCOVERY
  DISCOVERY --> SPECIFICATION
  SPECIFICATION --> PLANNING
  PLANNING --> READY
  READY --> IMPLEMENTING
  IMPLEMENTING --> VERIFYING
  VERIFYING --> REVIEWING
  REVIEWING --> DELIVERING
  DELIVERING --> COMPLETED
  SPECIFICATION --> BLOCKED
  PLANNING --> BLOCKED
  READY --> BLOCKED
  IMPLEMENTING --> BLOCKED
  VERIFYING --> IMPLEMENTING: bounded repair
  REVIEWING --> IMPLEMENTING: blocking finding
  BLOCKED --> DISCOVERY: resume/re-evaluate
  BLOCKED --> PLANNING: resume/re-plan
  FAILED --> DISCOVERY: explicit retry
  COMPLETED --> [*]
~~~

CANCELLED is a terminal outcome available from active states. BLOCKED means work can continue after a dependency, clarification, or approval is resolved. FAILED requires explicit retry or changed conditions.

## State transition rules

Every transition specifies current state and expected version, trigger and actor, preconditions and required artifacts, policy checks, resulting state/version, and event record. Persist transition and event transactionally. Reject stale updates using optimistic concurrency.

| State | Exit evidence |
|---|---|
| RECEIVED | Project and target revision resolved |
| DISCOVERY | RepositoryProfile for pinned commit |
| SPECIFICATION | Requirements and acceptance criteria |
| PLANNING | ImplementationPlan and VerificationPlan |
| READY | Plan validated and authorized |
| IMPLEMENTING | ChangeReport and candidate diff |
| VERIFYING | VerificationReport |
| REVIEWING | ReviewReport without unresolved blockers |
| DELIVERING | Branch/PR references and delivery evidence |
| COMPLETED | Final report and evidence references |
| BLOCKED | Blocker reason and resume condition |
| FAILED | Failure classification and diagnostics |
| CANCELLED | Termination and cleanup evidence |

A project may define local delivery without a PR. Its policy defines what completion means.

## Durable records

Conceptual records include Project, Task, WorkItem, Artifact, StateEvent, AgentRun, ToolInvocation, Approval, Execution, and Delivery.

Persist objective, requester, pinned target revision, current state/version, plan, work dependencies, role assignments, model/provider metadata, tool invocations, policy decisions, approvals, Git references, verification/review results, and delivery outcome.

Store large logs, diffs, test reports, and binaries outside the relational database. Store content hashes and durable references in the database.

## Reproducibility and recovery

Pin the target Git commit when a task is created. A moving branch must not silently change the source revision. Record model/provider and agent versions, prompt/template version, tool versions, execution image digest, resource/network policy, and verification commands.

Execution workers receive time-bounded leases. On lease expiry, mark execution suspect, inspect provider status, collect available evidence, reconcile worktree/Git state, then resume, restart, or block. A timeout does not prove a remote action failed. Reconcile before repeating branch creation, push, PR creation, or merge.

Retry classes:
- Transient infrastructure: network, rate limit, worker loss.
- Model output: malformed schema, incomplete response, context overflow.
- Engineering: compile/test failure, acceptance failure, review finding.
- Policy: denial, expired approval, missing permission.
- User dependency: missing requirement or unresolved ambiguity.

Retries are bounded and type-specific. Policy denials are not retried automatically.

## Completion invariant

A task cannot be completed because an agent says it is done. Completion requires acceptance criteria evaluated, mandatory checks passed or explicitly waived by authorized policy, no unresolved blocking review findings, delivery outcome recorded, approvals recorded, and final evidence persisted.

## Execution provider boundary

The control plane depends on an execution-provider interface. Conceptual operations:

~~~python
class ExecutionProvider(Protocol):
    def create_environment(self, request: EnvironmentRequest) -> EnvironmentHandle: ...
    def checkout_repository(self, handle: EnvironmentHandle, source: RepositorySource) -> CheckoutResult: ...
    def execute_command(self, handle: EnvironmentHandle, command: CommandRequest) -> CommandResult: ...
    def read_file(self, handle: EnvironmentHandle, path: WorkspacePath) -> FileContent: ...
    def write_file(self, handle: EnvironmentHandle, path: WorkspacePath, content: bytes) -> None: ...
    def collect_artifacts(self, handle: EnvironmentHandle, request: ArtifactRequest) -> list[ArtifactRef]: ...
    def destroy_environment(self, handle: EnvironmentHandle) -> CleanupResult: ...
~~~

This is conceptual, not a final API. The contract must also support cancellation, status inspection, lease renewal, streaming logs, and idempotency/reconciliation identifiers.

## Workspace model

Initially create a Git worktree per task and mount only that workspace into its container. Parallel work items use separate worktrees or isolated clones. Never permit concurrent writers in one checkout.

Lifecycle: pin source commit; create worktree; provision environment; mount approved paths; run commands through provider; collect logs/diff/reports; persist commit references; destroy environment and clean temporary data.

## Docker baseline

- Non-root user and no privileged mode.
- No host Docker socket mount.
- Read-only root filesystem where practical.
- Explicit writable workspace/temp paths.
- CPU, memory, process and disk limits.
- Command timeout and cancellation.
- Restricted network egress with approved exceptions.
- No host home or SSH-agent mounts.
- Short-lived task-scoped credentials only when needed.
- Image pinned by digest.
- Idempotent cleanup of containers, volumes and credentials.

Docker is not a perfect boundary against determined hostile workloads. Higher-risk multi-tenant execution may require hardened runtimes or microVMs.

## Command, credentials and network security

A command request includes task/work-item IDs, workspace-constrained working directory, executable and argument vector, allowlisted environment, timeout/resource profile, network policy, expected outputs, and artifact rules.

Avoid shell-string interpolation. If shell is needed for build compatibility, it runs inside the sandbox. Never interpolate model-generated strings into host shell commands.

Inject credentials only for the shortest required operation. Prefer short-lived tokens. Default arbitrary network egress to deny; allow approved registries/services explicitly and audit exceptions.

## Local and cloud providers

**Local:** Docker, Git worktrees, controlled local artifact storage, interactive logs and cancellation. Do not assume workstation availability for recovery.

**Cloud:** isolated worker pool, short-lived leases/heartbeats, durable object storage, worker replacement, per-task identity, scoped credentials, tenant quotas, and network isolation.

Both providers implement the same domain contract. Placement depends on data locality/sensitivity, user preference, dependencies/network, resource demand, cost/availability, and access to local resources. Policy may deny an unsafe placement.

## Artifacts and cleanup

Collect stdout/stderr, exit status/duration, Git diff, changed-file list, test/coverage reports, build/static-analysis reports, image digest, and command metadata. Redact secrets and preserve provenance.

After timeouts, inspect operation status before retrying. Cleanup is idempotent. A sweeper finds expired environments and collects evidence before deletion. Cleanup failures are recorded and surfaced.
