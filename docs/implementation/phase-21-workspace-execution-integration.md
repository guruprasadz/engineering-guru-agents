# Phase 21 — Workspace and execution integration

## Scope

Phase 21 connects the already implemented task-scoped Git worktree and isolated
execution provider through `WorkspaceExecutionAdapter`.

The adapter applies a validated `ImplementationProposal` to a task workspace
and runs explicitly supplied argv commands in an approved digest-pinned image.
It does not execute shell strings, infer commands from model output, or grant
policy capabilities.

## Safety properties

- Repository-relative paths only; traversal, `.git`, and symbolic-link parents
  are rejected.
- File writes use a temporary file, fsync, and atomic replacement.
- Docker image selection remains an operator configuration decision and the
  execution contract requires an immutable SHA-256 digest.
- Commands are argv arrays, not shell expressions.
- Output is bounded before it can be passed to a model or journal.
- Lease ownership is checked before environment creation and before each command.
- The environment is destroyed in a `finally` block.

## Integration boundary

Construct the adapter with an existing `WorkspaceManager`, an
`ExecutionProvider` (normally `DockerExecutionProvider`), and an approved
image digest. The caller remains responsible for policy authorization,
workspace creation, checkpointing, and selecting verification commands.

This phase does not claim that arbitrary repositories are safe to execute.
Docker isolation is defense in depth, not a substitute for host isolation.
