# ADR-003: Relational Workflow State with Transactional State Events

- **Status:** Proposed
- **Date:** 2026-12-21
- **Decision owners:** Project maintainers

## Context

Tasks must survive process restarts, container termination, model-provider changes, and interrupted tool calls. The system needs transactional state transitions, optimistic concurrency, approvals, audit history, and a path from local development to a hosted control plane.

Large logs, diffs, and test reports should not be stored as database blobs.

## Decision

Use a relational database as the authoritative store for workflow metadata.

For the first local version, use **SQLite** with write-ahead logging where supported and a single control-plane writer process. Use SQLAlchemy for persistence mapping and Alembic for schema migrations. Keep database access behind repository and unit-of-work interfaces.

Design and test the persistence layer so that **PostgreSQL** can replace SQLite when concurrent workers, hosted operation, or operational requirements justify it. Do not claim SQLite is a multi-worker distributed coordination system.

Represent workflow state using:
- Current task state and monotonically increasing state version.
- Append-only state transition/event records.
- Explicit task/work-item, artifact, agent-run, tool-invocation, execution, approval, and delivery records.
- Versioned schemas for durable artifacts and events.

A state transition must be committed in one database transaction that:
1. Checks the expected current state and version.
2. Validates transition preconditions in application logic.
3. Updates the current state and version.
4. Inserts the corresponding state event and audit metadata.
5. Persists any required outbox event for later dispatch.

Reject stale writes using optimistic concurrency. External side effects must not be performed inside a database transaction. Use an outbox/reconciliation pattern: persist intent, perform the external operation, then persist the observed result. If the process crashes between those steps, inspect external state before retrying.

Store large artifacts in a filesystem/object-store adapter. The database stores content hash, media type, size, provenance, and durable storage reference. Local filesystem storage is the first adapter; object storage can be added later.

## SQLite operating constraints

- One local control-plane process owns writes initially.
- Enable foreign keys and configure durability settings deliberately.
- Use short transactions and never hold a transaction open during model calls, command execution, or network requests.
- Back up the database and test restore.
- Use migrations for every schema change.
- Treat a busy/locked database as an explicit operational condition, not as a reason for unbounded retry.

## Alternatives considered

### JSON files as the primary store

Rejected. Atomic multi-record transitions, concurrent updates, indexed queries, and migrations become difficult to guarantee.

### SQLite only, with no migration path

Rejected. SQLite is suitable for a local single-process MVP, but future hosted workers require stronger concurrent write and operational characteristics.

### PostgreSQL from day one

Deferred. It is a sound hosted choice, but introduces local setup and operations before the first single-user workflow requires it. The persistence abstraction and migration discipline must prevent SQLite-specific assumptions from leaking into domain logic.

### Event sourcing as the entire data model

Rejected for now. An append-only transition log is valuable, but rebuilding every query from events adds complexity. Keep current-state projections plus append-only state events.

## Consequences

### Positive

- Local development has a low-friction durable store.
- State and transition evidence are atomic.
- Recovery can inspect both intended and observed external operations.
- PostgreSQL remains a credible evolution path.

### Costs and constraints

- SQLite concurrency is intentionally limited.
- Schema and event compatibility require discipline.
- Outbox dispatch and external reconciliation add implementation work.
- Backups and restore must be tested, not assumed.

## Revisit when

Move to PostgreSQL before enabling multiple independent control-plane writers, hosted multi-user operation, or worker concurrency that exceeds SQLite's safe operating envelope.
