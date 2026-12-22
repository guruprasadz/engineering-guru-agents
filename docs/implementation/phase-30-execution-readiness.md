# Phase 30: Docker and execution readiness validation

## Goal

Make readiness checks reflect the execution dependencies that workers actually need. A Docker binary on PATH is not evidence that the daemon is reachable or that the configured execution image is available.

## Changes

- `ega diagnostics --require-docker` now checks the Docker daemon using a bounded `docker info` request.
- Daemon unavailability, permission failures, and timeouts are reported as unhealthy.
- When `EGA_EXECUTION_IMAGE` is configured, diagnostics inspect that exact image locally.
- The image check uses the immutable digest-pinned image reference configured for the worker. It does not pull or execute untrusted code.
- Database and artifact-store checks remain independent and retain their component-level results.

## Operational use

```bash
EGA_EXECUTION_IMAGE='registry.example/ega@sha256:<64-hex-digest>' ega diagnostics --require-docker
```

A healthy result confirms database connectivity, artifact write/read integrity when configured, Docker daemon access, and local presence of the configured execution image. It does not claim that a particular repository build or test suite will succeed. A separate controlled smoke test should be performed when validating a newly provisioned execution host.

## Security

Diagnostics issue only read-only Docker informational and image-inspection commands. They do not mount workspaces, start containers, pull images, or execute repository-controlled commands.
