# Phase 11: Persistent Task Journal and Workflow Orchestrator

## Objective

Persist workflow history and checkpoints independently of agent processes, model context, and execution containers. Recover a task from relational state and durable artifact/workspace references.

## Delivered

- Append-only `workflow_events` with per-task monotonic sequence numbers.
- Event type, actor, structured JSON payload, optional correlation and idempotency keys, and optional state transition metadata.
- Unique constraints for per-task sequence and idempotency keys.
- Compare-and-swap sequence allocation to reject concurrent journal writers.
- Durable checkpoint events containing current step, completed steps, next action, artifact references, workspace checkpoint reference, and verification status.
- A deterministic orchestrator for state transitions, event recording, checkpoint creation, and recovery snapshots.
- A new Alembic migration; existing project/task/state-event records are preserved.

## Recovery model

The task row remains the authoritative current state and state version. The journal is the append-only history. A checkpoint is a resumable pointer set, not a copy of large artifacts. Diff, logs, reports, and workspace data remain in the Phase 8 artifact store and Phase 9 workspace manager. Recovery returns the current task, latest checkpoint, and recent journal events; callers then resolve the referenced artifacts and workspace checkpoint.

## Idempotency and concurrency

Every journal event receives a per-task sequence allocated with a conditional update. A stale writer fails rather than silently overwriting newer state. An idempotency key may be reused only for an identical event; reuse for different event content is rejected. State transitions continue to use the existing expected-state/version compare-and-swap.

## Boundaries

This phase does not invoke agents, execute commands, make policy decisions, grant permissions, create GitHub pull requests, or merge code. The orchestrator is deterministic application logic. Approval and authorization remain Phase 12 responsibilities.

## Validation

Run `pytest` and `ruff check .`. CI validates Python 3.11, 3.12, and 3.13.
