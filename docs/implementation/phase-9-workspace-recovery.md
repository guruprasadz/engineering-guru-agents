# Phase 9: Git Workspaces and Execution Recovery

## Goal

Provide one durable Git worktree per task and a checkpoint manifest that allows the control plane to reconcile a task after a process or container restart.

## Delivered

- Task-scoped Git worktree creation on a dedicated `ega/task-<task-id>` branch.
- Strict task-ID validation and containment under an operator-configured workspace root.
- Checkpoint manifests written atomically, containing repository/worktree identity, branch, HEAD commit, a content-addressed binary diff artifact, untracked paths, and optional Docker environment ID/image.
- Recovery validates the manifest, worktree root, branch, HEAD, repository common Git directory, and diff artifact integrity before returning a checkpoint.
- Explicit worktree cleanup operation; callers remain responsible for retention and policy checks.
- Tests for create/checkpoint/recover, missing worktree failure, task-ID traversal, and duplicate task workspaces.

## Recovery semantics and limitations

The worktree is durable host state. A Docker container is disposable: if it disappears, the orchestrator can create a new environment over the same worktree and continue from the checkpoint. The checkpoint stores the Docker environment identity for reconciliation, but this phase does not itself call the Docker provider or automatically restart containers.

A checkpoint records tracked-file changes as a Git binary diff artifact and records untracked paths. The untracked file contents remain in the durable worktree; they are not copied into the diff artifact. Therefore this is process/container recovery on a persistent host volume, not host-loss recovery or portable workspace reconstruction. If the worktree is missing or diverges from its checkpoint HEAD, recovery fails closed instead of guessing or discarding work.

The local filesystem manifest and artifact directory must be on durable, operator-controlled storage with appropriate permissions and backups. The repository and its Git configuration are treated as trusted local inputs; this adapter is not a hardened boundary for hostile Git configuration. Do not use it with arbitrary untrusted local repositories on a privileged host.

## Validation

Run `pytest` and `ruff check .`. GitHub Actions is the cross-version validation gate.
