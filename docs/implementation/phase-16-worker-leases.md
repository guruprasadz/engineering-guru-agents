# Phase 16: Durable Worker Leases and Ownership Fencing

## Objective

Allow multiple worker processes to coordinate task ownership through the relational database. A worker must not continue to act as the owner after its lease expires and another worker takes over.

## Data model

Each task has at most one lease row. The row records the owner identifier, a monotonically increasing fencing token, acquisition time, most recent heartbeat, and expiry time. Lease rows are separate from the task state machine: task state remains authoritative for business progress, while the lease is transient execution ownership.

## Semantics

- A worker acquires a lease for a task using a positive TTL.
- A second worker cannot acquire a live lease.
- Re-acquisition by the same owner while the lease is live is idempotent and does not rotate the fencing token.
- A heartbeat extends expiry only when owner and fencing token match and the existing lease has not expired.
- Once expired, a lease may be acquired by another worker. Re-acquisition increments the fencing token.
- A stale worker cannot heartbeat or release a successor's lease.
- Lease APIs use database conditional updates so stale ownership is rejected.
- Lease expiry uses UTC timestamps. Callers may inject a clock value for deterministic tests.

## Safety boundary

A fencing token is useful only when downstream side-effecting resources also validate it. This phase provides durable lease ownership and an API contract; it does not yet make Docker, Git workspace mutation, or GitHub APIs enforce fencing tokens. Workers must not treat a lease as a substitute for task state-version checks or policy authorization.

## Validation

Tests cover acquisition, owner idempotency, heartbeat renewal, concurrent-owner rejection, expiry takeover, stale heartbeat/release rejection, and unknown-task handling. CI remains the validation gate across Python 3.11, 3.12, and 3.13.

## Follow-up

The next increment should bind lease validation to orchestration entry points and add a polling worker runner with bounded concurrency, graceful shutdown, and expired-lease reconciliation.
