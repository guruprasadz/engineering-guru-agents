# Phase 17: Lease-Aware Worker Runtime

## Objective

Turn the durable lease primitive from Phase 16 into a usable multi-process worker runtime. A worker claims eligible tasks, renews ownership while processing, and must stop before the next protected side effect if ownership is lost.

## Runtime

- Polls tasks in READY, IMPLEMENTING, VERIFYING, REVIEWING, and DELIVERING states. Tasks still in discovery/planning, blocked, failed, completed, or cancelled are not automatically executed.
- Uses a process-unique lease owner derived from the configured worker identity. Two processes with the same human-readable worker ID therefore do not share an idempotent lease.
- Bounds parallel task execution with max_concurrency and batch_size.
- Uses a separate database session for each heartbeat.
- Stops polling on SIGINT/SIGTERM and waits for the active batch to finish.
- Records worker_failed and worker_succeeded journal events without copying exception messages into the durable journal.
- Applies retry backoff and a maximum consecutive failure count to avoid hot retry loops.
- Relies on lease expiry for crash recovery. A later worker can acquire the expired lease and receives a higher fencing token.

## Lease guard

The handler receives a LeaseGuard. It must call assert_owned() immediately before every side effect. The LeaseAwareExecutionProvider checks ownership before create, inspect, execute, cancel, and destroy operations. If the heartbeat loop marks ownership lost while a command is executing, the adapter cancels the task's execution environment and rejects the result.

WorkspaceManager accepts an optional lease_guard and checks it before worktree creation, checkpoint persistence, and removal. GitHubDeliveryService accepts an optional lease_guard and checks it before push, pull-request creation, and merge operations.

The guard is optional on existing adapters for backward compatibility. Production worker handlers must pass the guard to every side-effecting adapter. The fencing token cannot make an external service enforce ownership unless that service itself understands the token. In particular, a remote Git push already in flight cannot be atomically fenced by GitHub; the delivery service checks ownership before and after the push and will not proceed to pull-request creation after ownership loss.

## CLI

A worker handler is a Python callable with signature `handler(task: TaskData, lease: LeaseGuard) -> None`. Configure it using `--handler package.module:function` or `EGA_WORKER_HANDLER`.

Example:

```bash
ega worker --handler my_app.worker:handle_task
ega worker --handler my_app.worker:handle_task --once --max-concurrency 1
```

Useful environment variables:
- `EGA_WORKER_HANDLER`: import path for the handler.
- `EGA_WORKER_ID`: human-readable worker identity. A unique process suffix is always added.
- Existing database configuration remains shared with the CLI and application.

The worker does not create model, execution, workspace, or delivery dependencies implicitly. The configured handler is the composition root and must construct those dependencies and inject the supplied lease guard.

## Retry semantics

Only consecutive worker_failed journal events since the last worker_succeeded event count toward max_attempts. Failed work is not marked FAILED automatically because only the task workflow owns state transitions. Once the attempt limit is reached, an operator or higher-level workflow must explicitly decide whether to unblock, retry, or fail the task.

## Validation

Tests cover READY-task claiming, success and failure journal events, lease release, concurrent workers, expiry detection, retry backoff, fenced execution calls, workspace fencing, and delivery fencing. CI validates supported Python versions.
