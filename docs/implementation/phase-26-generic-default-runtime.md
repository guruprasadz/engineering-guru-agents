# Phase 26 — Generic default runtime and provider bootstrap

## Status

This document proposes the implementation contract for the next runtime milestone.
It deliberately does not claim that the default worker runtime is already wired.
The current worker still requires an operator-supplied handler or
`PipelineServices` factory.

## Architectural decision

Engineering Guru is a generic software-engineering platform. It must not ship
one integration package, agent factory, or workflow implementation per customer
repository. A project is a repository registration plus a generic, reproducible
repository profile. The same platform runtime processes tasks for every
registered project.

Provider credentials are platform-level configuration. A credential enables
only its corresponding provider. It does not grant repository access, GitHub
permissions, policy approvals, or execution privileges.

## Intended operator experience

A deployment configures provider credentials once, for example
`OPENAI_API_KEY`, and configures GitHub and execution credentials separately.
The CLI then uses the built-in runtime:

```bash
ega project create --name my-service --repository https://github.com/org/my-service
ega project inspect PROJECT_ID
ega task create --project-id PROJECT_ID --objective "Implement the requested change"
ega worker
```

Task creation remains a durable intake operation. It must not bypass the
existing discovery, specification, planning, READY-state, review, delivery,
or explicit approval gates. The worker processes only states that the existing
state machine makes claimable.

## Work packages

### 26.1 Provider bootstrap

- Read provider credentials from the worker process environment or an approved
  secret injection mechanism. Never persist credentials in the project or task
  database, repository profile, workflow journal, or logs.
- Initialize configured provider adapters once per worker process.
- Register only explicitly configured model IDs.
- Keep provider identity, endpoint, model ID, and capability metadata separate
  from credentials.
- Do not fabricate context windows, structured-output/tool-call support,
  accepted data classifications, benchmark scores, prices, or latency.
  Required catalog metadata must be verified or explicitly supplied by the
  operator. Unknown capabilities must fail closed.
- Report a clear startup diagnostic when no usable provider/model combination
  is configured. Do not start a worker that appears healthy but cannot invoke
  a model.

### 26.2 Generic application runtime

Implement a built-in composition root that creates the existing model gateway,
repository reader, repository analyst, requirements analyst, implementation
agent, verifier, workspace manager, execution adapter, policy engine, GitHub
delivery service, and pipeline worker.

The composition root must depend on platform contracts and configuration. It
must not import a customer repository, customer-specific package, or
repository-named Python module.

Preserve `PipelineServices` as an advanced extension seam. The default
composition is used when no custom factory is provided. Existing explicit
`--handler` and `--pipeline-services-factory` behavior remains supported.

### 26.3 Generic repository adaptation

Use the existing deterministic repository inspection/profile implementation as
the starting point. Extend it only through generic metadata and bounded,
read-only discovery. The profile may identify languages, frameworks, package
managers, manifests, and candidate build/test/lint commands.

A discovered command is evidence, not authorization. Never execute a command
because a model or manifest suggested it. The runtime must validate commands
against operator policy, an approved execution image, resource limits, and
workspace isolation before execution.

Do not send a complete repository or secret-bearing files to a model. Continue
to apply sensitive-path exclusions and bounded context assembly. Data
classification requirements must be enforced by model routing before any
repository content is sent to a provider.

### 26.4 Pipeline behavior

The generic pipeline should use the existing stage and journal contracts:

1. Read the registered project and pinned repository profile.
2. Build bounded context for the task.
3. Produce a structured implementation proposal.
4. Apply the proposal only inside the task-scoped workspace.
5. Run independently configured verification commands in the approved
   execution environment.
6. Ask the independent verifier to evaluate acceptance criteria and command
   evidence.
7. Run a separate review gate.
8. Deliver a branch and pull request only after the existing policy
   authorization and delivery checks succeed.

The implementation agent must not provide its own verification result.
Model-proposed tool calls remain data and are never executed directly.
A passing model assessment cannot override a failed command, policy denial,
lost lease, or missing approval.

### 26.5 End-to-end acceptance tests

Use a temporary local Git repository, deterministic fake model provider,
fake execution provider, and fake GitHub transport. The test must exercise the
same default composition root used by the CLI, without importing or creating a
repository-specific Python integration.

Cover at least:

- Provider bootstrap with a configured key and explicit model metadata.
- Missing credentials and incomplete model metadata.
- Secret redaction and classification-based routing.
- Repository profile discovery and sensitive-path exclusion.
- Proposal application in an isolated task workspace.
- Independent verification and review rejection.
- Lease loss during execution and before delivery.
- Policy denial and absent delivery approval.
- Durable restart/replay and idempotent stage behavior.
- Pull-request delivery reconciliation after an ambiguous network failure.

CI must not require live model, GitHub, or Docker credentials. Live provider
smoke tests must be opt-in and must never run on untrusted pull requests.

## Acceptance criteria

- `ega worker` starts the built-in generic runtime without a
  `--pipeline-services-factory` when valid platform configuration is present.
- A project can be registered without installing project-specific Python code.
- The same worker binary can process two unrelated repository fixtures using
  repository profiles and generic policy configuration.
- Provider keys are never written to persistent state or logs.
- Missing or ambiguous model capabilities fail closed with actionable
  diagnostics.
- No task can bypass the current workflow state machine or delivery approval.
- All existing tests and the full CI matrix remain green.
- Documentation clearly distinguishes configured capabilities from
  operator-approved actions.

## Explicit non-goals

- Per-repository agent packages or factories.
- Automatic execution of arbitrary repository scripts.
- Automatic pull-request merging.
- Treating an API key as authorization to read repositories or execute code.
- Inventing model evaluation, pricing, latency, or capability metadata.
- Replacing the existing task state machine or human approval controls.
