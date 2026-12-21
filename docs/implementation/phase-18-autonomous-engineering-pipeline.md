# Phase 18: End-to-End Autonomous Engineering Pipeline

## Objective

Connect the worker runtime to a resumable implementation, verification, review, and delivery sequence. The pipeline is a control-plane coordinator; it does not grant model agents direct filesystem, shell, GitHub, or approval capabilities.

## Runtime contract

- A task must reach READY through the existing discovery, specification, and planning workflow.
- A worker invokes `AutonomousEngineeringPipeline.run(task, lease_guard)`.
- The pipeline advances through IMPLEMENTING, VERIFYING, and REVIEWING.
- Verification failures may return to IMPLEMENTING for a bounded number of correction cycles (0–5).
- A successful independent review records a durable approval event and leaves the task in REVIEWING until separate delivery authorization is granted.
- Delivery requires a separate `delivery_authorized(task, lease_guard)` decision. Only then can the task enter DELIVERING and invoke the delivery adapter. REVIEWING remains worker-claimable while approval is pending.
- Successful delivery transitions the task to COMPLETED. Failed callbacks propagate to the worker retry policy.

## Durable recovery and idempotency

Every completed stage writes a compact `pipeline_stage_completed` journal event. On restart, the pipeline reconstructs completed stage outputs from the journal and resumes from the persisted task state. Stage handlers receive a deterministic idempotency key and must use it for external writes. This closes the ordinary worker-restart gap, but cannot make a non-idempotent external service transactional with the local journal. If a process dies after an external side effect and before journaling its result, the handler must reconcile by idempotency key or inspect remote state before repeating the action.

The pipeline checks the lease before and after each stage and before each state transition or approval boundary. The injected callbacks must also pass the lease guard to execution, workspace, policy, and delivery adapters.

## Composition

Construct `PipelineServices` with four narrowly scoped callbacks:

- `implement(task, guard, context)`: produce/apply the implementation in a task workspace.
- `verify(task, guard, context)`: run deterministic commands and independent verification; return `{"passed": true|false, ...}`.
- `review(task, guard, context)`: perform an independent review; return `{"approved": true|false, ...}`.
- `deliver(task, guard, context)`: publish the reviewed change through the policy-gated delivery adapter.
- `delivery_authorized(task, guard)`: check a separate, task/resource-bound human approval before delivery.

Each callback returns a JSON-serializable object of at most 24 KB. Store larger reports and diffs in the content-addressed artifact store and return only their references. Callback code is the composition root and must use the existing agent and adapter contracts rather than bypassing them.

## Safety boundary

The pipeline never auto-merges a pull request. Delivery authorization is distinct from review approval. Merge approval remains governed by the existing policy engine and GitHub delivery adapter. Model output is data, not executable shell input; commands must be structured argv and pass the existing execution policy. A lease guard is required for every side effect. External side effects must be idempotent or reconcilable because the database journal and remote systems do not share a transaction.

## Validation

Tests cover the complete happy path, durable stage recovery, explicit delivery approval, bounded verification correction, and review rejection. CI remains the final runtime validation gate.
