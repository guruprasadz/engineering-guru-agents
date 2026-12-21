# ADR-005: Docker-First Execution Behind a Provider Boundary

- **Status:** Proposed
- **Date:** 2026-12-21
- **Decision owners:** Project maintainers

## Context

Repository code, package installation hooks, build scripts, tests, and generated commands are untrusted. They must not execute in the control-plane process or receive ambient workstation credentials.

The initial product should run locally with a clear path to cloud workers. The execution contract must not expose Docker-specific concepts to the workflow domain.

## Decision

Implement a Docker-backed local execution provider first, behind a platform-owned ExecutionProvider interface.

The control plane creates a task-scoped Git worktree and asks the provider to create an isolated environment. Only approved workspace and temporary paths are writable. Commands are passed as an executable plus argument vector, with a workspace-constrained working directory, allowlisted environment, timeout, resource profile, network policy, and artifact rules.

Baseline controls:
- Non-root container user.
- No privileged mode and no host Docker socket mount.
- Read-only root filesystem where practical.
- Explicit writable workspace and temporary directories.
- CPU, memory, process, disk, and wall-clock limits.
- Command cancellation and environment destruction.
- Image pinned by immutable digest.
- No host home directory, SSH agent, or ambient cloud credentials.
- Short-lived, task-scoped credentials injected only for the operation that needs them.
- Network egress denied by default, with explicit allowlisted exceptions.
- Secret redaction before logs or artifacts are persisted.

The provider contract must support environment creation, repository checkout, command execution, file operations, artifact collection, status inspection, log streaming, cancellation, lease renewal, and idempotent cleanup. It must return stable operation identifiers so the control plane can reconcile uncertain outcomes.

The Docker daemon and its host remain trusted infrastructure. Do not expose daemon access to agents or task containers. Document this trust assumption in local setup and threat modeling.

Docker alone is not a sufficient security boundary for hostile multi-tenant workloads. Before running untrusted third-party tasks in a shared hosted service, evaluate hardened container runtimes or microVM isolation, tenant-specific identities, kernel attack surface, egress controls, and abuse monitoring.

## Alternatives considered

### Execute commands directly on the host

Rejected. It exposes the workstation and ambient credentials to repository code and makes cleanup/resource controls unreliable.

### Docker socket mounted inside task containers

Rejected. Access to the daemon can effectively grant host-level control and defeats the intended boundary.

### Kubernetes as the initial execution platform

Deferred. It adds cluster operations without helping the first local single-user workflow. The provider interface leaves room for a future scheduler.

### MicroVMs from the first local prototype

Deferred. They may provide a stronger isolation boundary, but add operational and development complexity. Docker is an MVP baseline, not a claim of hostile-code containment.

## Consequences

### Positive

- Repository commands are separated from control-plane authority.
- Local execution is practical and reproducible.
- Provider abstraction supports future cloud execution.
- Resource, network, and credential policy is explicit.

### Costs and constraints

- Docker daemon security becomes part of the trusted computing base.
- Network restrictions and credential injection need careful implementation.
- Local execution cannot recover after workstation loss unless state and artifacts are persisted elsewhere.
- Higher-risk workloads may require a different isolation technology.

## Revisit when

Before enabling shared multi-tenant hosted execution, perform a threat model and select an isolation boundary appropriate to the adversary and workload. Do not treat this ADR as authorization to run arbitrary hostile code in a shared Docker daemon.
