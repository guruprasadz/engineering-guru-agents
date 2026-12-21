# Phase 7: Isolated Execution Provider

## Goal

Introduce the first executable boundary for repository tasks. Application services call a provider-neutral contract; the initial adapter uses the Docker CLI to run commands in task-scoped containers.

## Delivered scope

- Immutable Pydantic contracts for environment requests, resource limits, command requests/results, handles, and inspection.
- An `ExecutionProvider` protocol independent of Docker.
- A Docker adapter that accepts only administrator-approved, digest-pinned images.
- A task-scoped workspace bind mount and explicit resource limits.
- Non-root execution, read-only container root, dropped Linux capabilities, no-new-privileges, no network, and no implicit image pulls.
- Argument-vector command execution. Model-generated input is never interpolated into a host shell command.
- Workspace-relative working directories and a small environment-variable allowlist.
- Command deadlines. A timed-out command causes the entire environment to be stopped to avoid leaving an orphan process.
- Inspection, cancellation, and idempotent cleanup operations.
- Fake-Docker tests that validate command construction and isolation policy without requiring Docker in CI.

## Security boundary and trust assumptions

The Docker daemon and execution host remain trusted infrastructure. The task container receives no Docker socket, host home directory, SSH agent, or ambient credentials. The provider mounts only the task workspace. Network access is disabled for this first adapter.

Only images configured in the provider's explicit allowlist may run. Images must use an immutable `@sha256:` digest and are started with `--pull=never`, so the host administrator must pre-provision the approved image. This avoids unreviewed image changes and network pulls during task startup.

The provider does not create Git worktrees, clone repositories, persist task state, manage model context, retain artifacts, or make policy decisions. Those responsibilities belong to the workspace manager, control plane, and artifact/context services.

## Important limitations

- This is a local Docker adapter, not a hardened multi-tenant security boundary. The Docker daemon and host kernel are trusted.
- Network is always disabled. A future policy-controlled network broker is required for dependency installation.
- The workspace is writable by the container. The caller must provide a task-scoped workspace and must not mount a developer's general working tree.
- The first implementation captures command output in memory. Output-size quotas and streaming log collection are follow-up work before untrusted large-output workloads.
- Container identifiers can be re-inspected after process restart, but the control plane must persist the returned handle and reconcile it after worker failure.
- The provider does not itself implement durable checkpoints or artifact storage.
- The default container keepalive command requires `sleep` in the approved image.

## Local prerequisites

- Docker Engine or Docker Desktop available to the trusted execution host.
- A preloaded, approved execution image tagged by immutable digest.
- The task workspace created and populated by the application before environment creation.

## Validation

The fake Docker runner makes tests deterministic and independent of a Docker daemon. CI remains the authoritative cross-version validation gate.
