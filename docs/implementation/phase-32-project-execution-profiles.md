# Phase 32: policy-controlled project execution profiles

## Goal

Allow different projects to use different operator-approved build images, verification commands, resource budgets, and command timeouts without creating repository-specific worker implementations.

## Configuration

Set `EGA_PROJECT_EXECUTION_PROFILES` to a JSON object keyed by registered project ID. Each entry has this shape:

```json
{
  "project-id": {
    "image": "registry.example/ega@sha256:<64-hex-digest>",
    "verification_commands": [
      ["python", "-m", "pytest"],
      ["ruff", "check", "."]
    ],
    "resources": {
      "cpu_cores": 2,
      "memory_mb": 2048,
      "pids_limit": 256
    },
    "command_timeout_seconds": 900
  }
}
```

A project without an explicit entry uses the existing global worker configuration. Unknown profile fields are rejected. Profile maps are bounded to 500 project entries.

## Enforcement

- Images must use immutable SHA-256 digests and must be in the Docker provider's startup allowlist.
- Verification commands are explicit argv arrays supplied by the operator. Repository files and model output cannot add commands.
- CPU, memory, PID, and timeout limits are validated against the existing hard upper bounds.
- Docker isolation remains fixed: no network, read-only container root, non-root UID, dropped Linux capabilities, and no-new-privileges.
- Project profiles can select within these bounds. They cannot enable networking, privileged mode, host mounts, secrets, or arbitrary environment variables.
- The generic worker resolves the profile from the task's registered project ID and passes it to the execution boundary for verification.

## Operational notes

Changing this environment setting requires restarting workers. Keep profile configuration in a protected deployment secret/configuration store. A profile is operator policy, not repository metadata and not a model-generated artifact.
