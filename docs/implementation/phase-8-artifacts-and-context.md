# Phase 8: Durable Artifacts and Context Assembly

## Goal

Introduce a provider-neutral artifact boundary and deterministic context assembly. Large outputs remain outside the relational database; model invocations receive only bounded, relevant evidence.

## Delivered in this phase

- Immutable artifact references containing a SHA-256 digest, byte size, and media type.
- Filesystem-backed content-addressed storage with atomic publication, deduplication, size limits, and read-time integrity verification.
- A deterministic context builder that orders evidence by explicit priority and stable key, estimates token usage conservatively, reserves output/safety budget, and reports omitted or truncated items.
- Required context items fail closed when they cannot fit. Lower-priority evidence is omitted rather than silently displacing critical task context.
- Tests cover round trips, deduplication, size limits, tampering, deterministic ordering, and budget enforcement.

## Important boundaries

The filesystem store is a local adapter, not yet an object-store abstraction or multi-host shared store. Its root directory must be operator-controlled and backed up. The SHA-256 digest verifies integrity; it does not provide encryption or access control.

Token estimation is deliberately approximate and must not be treated as the selected model's tokenizer. A future model adapter should expose tokenizer-aware counting where available. The builder is deterministic and model-independent so a provider switch does not change durable task state.

This phase does not yet persist task journal records or artifact metadata in SQL, restore Git worktrees, or resume Docker environments. Those are the next workspace/recovery integration phase. Context items are supplied by the caller; repository-aware retrieval and compaction are also subsequent work.

## Validation

Run `pytest` and `ruff check .`. CI is the authoritative cross-version gate.
