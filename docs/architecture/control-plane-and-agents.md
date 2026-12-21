# Control Plane and Agent Architecture

## Control-plane ownership

The control plane is the trusted decision-making layer. It decides what should happen next, which role should perform it, which model capability is required, and whether evidence is sufficient to advance.

It must not run repository build scripts or arbitrary shell commands in its own process.

## Modules

- **Application services:** use cases such as register project, inspect project, create task, get status/plan/report, approve action, cancel task, and resume task. CLI and future web UI call these same services.
- **Workflow orchestrator:** sole authority for state transitions, scheduling, bounded retries, deadlines, cancellation, recovery, approvals, and event emission.
- **Agent coordinator:** invokes named roles with versioned contracts, assembles bounded context, requests model capabilities, validates output schemas, and records execution metadata.
- **Model router:** selects a model using hard capability constraints first, then quality, availability, latency, cost, and context fit.
- **Policy engine:** evaluates normalized actions and returns ALLOW, DENY, REQUIRE_APPROVAL, or ALLOW_WITH_CONSTRAINTS.
- **Tool gateway:** validates tool requests, resolves project/task scope, checks policy, obtains approval, injects scoped capabilities, dispatches adapters, and records results.
- **Approval service:** stores explicit approvals bound to an action, target, scope, and content digest.
- **Persistence:** stores workflow records and audit events transactionally.

## Orchestration invariant

Model output may propose a plan or action, but only orchestrator code may commit a workflow transition. Agents cannot change task state, authorize side effects, or declare the task complete.

## Model routing contract

Agents request capabilities rather than provider-specific model identifiers. A request may include task type, language, context size, reasoning level, structured-output support, tool support, latency preference, cost ceiling, and data-handling constraints.

The router filters candidates against hard requirements and ranks eligible candidates using evaluation quality, availability, latency, cost, and context fit. Fallback is allowed only to another model satisfying the same hard constraints. Record provider/model version, selection reason, evaluation version, configuration, latency, token usage, and cost where available. Never silently relax privacy or tool requirements.

## Policy contract

Policy inputs include actor/role, project, task, action type, target resource, requested scope, data classification, execution environment, and risk context. Persist rule version, decision, constraints, reason, and approval reference.

Recheck policy at execution time. A plan approved earlier may be stale if permissions, repository state, or risk changes.

Approvals are not conversational acknowledgements. They record approver identity, timestamp, action digest, scope, expiry, and decision. Materially changed actions require fresh approval.

## Initial agent roles

| Role | Responsibility | Output |
|---|---|---|
| Repository Analyst | Inspect target revision and conventions | RepositoryProfile |
| Requirements Analyst | Clarify objective and acceptance conditions | Requirements |
| Planner | Decompose work and dependencies | ImplementationPlan |
| Architect | Identify design constraints | DesignProposal |
| Implementer | Modify isolated workspace | ChangeReport |
| Verifier | Execute checks against criteria | VerificationReport |
| Reviewer | Inspect diff and evidence independently | ReviewReport |
| Delivery Coordinator | Prepare branch/PR and summary | DeliveryReport |

For small tasks, requirements and planning may be combined. Verification and review remain independent from implementation.

## Structured artifact contracts

Every artifact has a schema version, artifact ID, type, project/task IDs, producing role and version, source revision, timestamp, and typed content.

Core content contracts:

- **RepositoryProfile:** repository URL and commit; languages/frameworks/build tools; module map; entry points; test commands; formatting/lint/type-check conventions; CI and ADR references; confidence/provenance for inferences.
- **Requirements:** objective, assumptions, in/out of scope, functional/non-functional requirements, stable acceptance-criteria IDs, open questions, risk and data sensitivity.
- **ImplementationPlan:** ordered work items, dependencies, target modules, expected behavior, acceptance mapping, verification steps, risk and rollback notes.
- **VerificationPlan:** checks mapped to every acceptance criterion, command/tool, environment, expected result, mandatory flag.
- **ChangeReport:** changed files, rationale, behavior, tests, limitations, plan deviations, diff/commit references.
- **VerificationReport:** check IDs, commands, exit status, duration, outcome, artifact references, criteria coverage, skipped-check reasons.
- **ReviewReport:** severity, category, file/line or artifact reference, explanation, reproducibility, remediation. A clean review states its coverage limits.

## Tool permissions

Role-level tool availability is not authorization. Final authorization is action-scoped.

Repository Analyst and Reviewer are read-only. Planner and Architect may propose but not write. Implementer writes only to the task worktree. Verifier executes approved checks without modifying implementation. Delivery Coordinator uses policy-controlled Git operations.

## Parallelism and repair

Start sequentially. Parallelize only independent work items after dependency and file-conflict analysis. Use separate worktrees for parallel writers and verify the integrated candidate.

A repair request contains finding IDs/evidence, affected acceptance criteria, files in scope, retry count/budget, and constraints. The orchestrator caps repair attempts and blocks the task when progress stalls.

## Failure handling

Model timeouts receive bounded retries or eligible fallback. Invalid output is rejected. Worker loss triggers lease expiry and reconciliation. Policy denial stops the action. Approval expiry pauses the task. Git timeouts require remote-state inspection before retry. Cancellation stops new work and active execution while retaining audit evidence.
