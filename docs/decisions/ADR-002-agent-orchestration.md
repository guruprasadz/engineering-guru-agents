# ADR-002: Deterministic Orchestrator with Contract-Driven Specialist Roles

- **Status:** Proposed
- **Date:** 2026-12-21
- **Decision owners:** Project maintainers

## Context

The platform uses multiple specialist roles to inspect repositories, clarify requirements, plan changes, implement, verify, review, and deliver. Model output is probabilistic. Workflow state, permissions, retries, and completion decisions must be deterministic, auditable, and recoverable.

An agent framework may simplify model/tool invocation, but it must not become the authority for durable workflow state or policy.

## Decision

Implement a **platform-owned deterministic workflow orchestrator**. It owns task state, transitions, scheduling, deadlines, retries, cancellation, approval pauses, and recovery.

Use named specialist roles with versioned input/output contracts. The initial roles are Repository Analyst, Requirements Analyst, Planner, Architect, Implementer, Verifier, Reviewer, and Delivery Coordinator.

Each role returns a typed artifact. The coordinator validates the artifact against its schema and records provenance before the orchestrator can use it as transition evidence.

The initial execution strategy is sequential. Add parallel work only when the plan proves that work items are independent, file ownership is non-conflicting, and integration verification is defined.

Use bounded repair loops. Every repair attempt must identify the blocking finding, affected acceptance criteria, permitted files, retry budget, and required re-verification. The orchestrator stops when the budget is exhausted or progress stalls.

An agent may propose an action. It cannot authorize the action, mutate durable task state, waive acceptance criteria, or declare completion.

## Framework boundary

Treat any agent SDK or orchestration library as an implementation detail behind platform interfaces. It may provide model invocation, tool-call parsing, or role execution support. It may not own:
- Durable task state or transition rules.
- Policy decisions or approval records.
- Retry budgets and recovery semantics.
- Completion invariants.
- The authoritative audit trail.

Do not select a framework solely for its agent graph abstractions. Evaluate it against structured output reliability, tool isolation, cancellation, tracing, testability, provider portability, and ability to run under the platform's own orchestration.

## Alternatives considered

### Free-form multi-agent collaboration

Rejected for the initial version. Dynamic delegation and agent-created teams make cost, state, authorization, reproducibility, and failure recovery harder to constrain.

### Framework-owned workflow graph

Not selected as the source of truth. A framework may be adopted as an adapter if it meets the boundary above, but persisted state and transitions remain platform-owned.

### One general-purpose agent

Rejected as the default. It combines implementation and evaluation responsibilities and makes independent verification difficult. Small tasks may combine requirements and planning, but implementation and verification/review remain separate roles.

## Consequences

### Positive

- Workflow behavior remains testable without calling a model.
- State transitions can be replayed, audited, and recovered.
- Specialist contracts make role behavior replaceable and evaluable.
- Independent verification reduces self-assessment risk.

### Costs and constraints

- The platform must implement orchestration, scheduling, and recovery logic.
- Contract versioning and migration become product responsibilities.
- Sequential execution may be slower for independent tasks, but is easier to validate initially.

## Revisit when

Consider constrained parallel execution after sequential workflows are reliable and evaluation data shows a meaningful benefit. Consider hierarchical supervision only when static specialist coordination is demonstrably insufficient.
