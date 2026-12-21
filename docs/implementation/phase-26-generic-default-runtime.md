# Phase 26 — Generic default runtime and provider bootstrap

## Implementation status

The built-in composition root and default `ega worker` entry point are now
implemented on the Phase 26 branch. The implementation composes the existing
model gateway, repository profiler, structured agents, bounded context builder,
workspace manager, Docker execution provider, policy engine, and GitHub delivery
adapter. It does not load Python code from a customer repository.

The end-to-end acceptance matrix and full CI run remain required before this
phase can be considered complete. Do not treat a branch push or a successful
worker startup as evidence that an entire task completed.

## Architectural decision

Engineering Guru is a generic software-engineering platform. It does not ship
one integration package, agent factory, or workflow implementation per
customer repository. A project is a repository registration. The same platform
runtime adapts through a deterministic repository profile and bounded,
read-only source discovery.

Provider credentials are platform-level configuration. A credential enables
only its corresponding provider. It does not grant repository access, GitHub
permissions, policy approvals, or execution privileges.

## Runtime configuration

The default worker requires the model bootstrap settings documented in
[provider bootstrap configuration](phase-26-provider-bootstrap-configuration.md).
It also requires:

| Variable | Purpose |
|---|---|
| `EGA_EXECUTION_IMAGE` | Operator-approved Docker image pinned by `@sha256:` digest. |
| `EGA_VERIFICATION_COMMANDS` | JSON array of argv arrays. These are the only commands the worker executes. |
| `GITHUB_TOKEN` | Separate GitHub token used only for branch push and pull-request creation. |
| `EGA_GITHUB_BASE_BRANCH` | Target branch for pull requests. Defaults to `main`. |
| `EGA_REPOSITORY_DATA_CLASSIFICATION` | Classification sent to the model router. Defaults to `internal`. |
| `EGA_POLICY_ACTOR` | Worker identity used for policy authorization. Defaults to `engineering-guru-worker`. |

Example command allowlist:

```bash
export EGA_VERIFICATION_COMMANDS='[["python","-m","pytest"],["ruff","check","."]]'
```

The commands are passed as argument vectors. They are not interpreted by a
shell. The worker never executes commands suggested by a model or discovered in
a repository manifest. The Docker execution environment has no network access.
The selected image must already contain the toolchain and dependencies needed
by the allowlisted commands.

The model API key, GitHub token, and any future provider credentials must be
injected through the worker process environment or a secret manager. They are
not stored in task records, workflow events, repository profiles, or model
descriptors.

## Operator workflow

Register and inspect a public HTTPS repository:

```bash
ega project create --name my-service --repository https://github.com/org/my-service
ega project inspect PROJECT_ID
```

Create a task:

```bash
ega task create --project-id PROJECT_ID --objective "Implement the requested change"
```

The task intake command does not skip the existing discovery, specification,
or planning states. Advance it through the validated state-transition CLI
using the current state version until it reaches `READY`. The worker claims
only states allowed by the existing lease-aware worker.

Start the built-in worker without a custom handler or
`--pipeline-services-factory`:

```bash
ega worker
```

The explicit `--handler` and `--pipeline-services-factory` extension paths
remain available for advanced deployments.

### Pull-request delivery approval

Delivery is separately gated by a durable, task-bound policy approval. After
the implementation has passed verification and independent review, request
approval:

```bash
ega policy approval-request --task-id TASK_ID \
  --requested-by engineering-operator \
  --reason "Authorize delivery of the independently reviewed change"
```

A different operator must approve or reject the request:

```bash
ega policy approval-decide --approval-id APPROVAL_ID \
  --decision approve --decided-by release-approver \
  --reason "Reviewed the delivery request"
```

The worker re-checks the approval against the exact task, repository, delivery
capability, and resource before pushing a branch and opening a pull request.
Approval to create a pull request does not authorize merging. The runtime does
not automatically merge pull requests.

**Identity limitation:** the current CLI records the operator identities supplied
through `--requested-by` and `--decided-by`; it does not authenticate those
identities. Restrict access to the control-plane host and CLI to trusted
operators. An authenticated SSO/identity-provider integration is required
before exposing approval operations to multiple remote users.

## Runtime behavior and security boundaries

1. The worker loads the registered project and inspects a pinned repository
   commit using the existing public-HTTPS repository reader.
2. It clones or reuses a local repository cache and verifies the checkout
   against the inspected commit.
3. It reads only bounded, tracked, non-sensitive source files and assembles
   model context within a fixed token budget.
4. The repository analyst and requirements analyst produce structured
   artifacts. The implementation agent produces a proposal; it cannot write
   files or execute tools.
5. The proposal is applied only inside a task-scoped Git worktree. The durable
   workspace checkpoint is retained for restart recovery.
6. Verification runs only the operator-configured argv commands in the
   approved digest-pinned Docker image. The container is non-root, drops
   capabilities, has no network, and receives bounded CPU, memory, and process
   limits.
7. The verifier evaluates acceptance criteria and actual command results. A
   non-zero command exit prevents verification from passing.
8. A separate model invocation performs code review. It cannot execute code or
   override failed verification.
9. The pipeline waits for a durable, independently decided policy approval
   before branch push and pull-request creation. The GitHub delivery adapter
   separately checks branch and pull-request capabilities and the task lease.

The initial repository reader supports public HTTPS repositories hosted on
GitHub, GitLab, and Bitbucket. Private repository authentication, additional
model providers, multi-provider model catalogs, and richer project-profile
persistence are not implied by this implementation.

## Required validation before phase completion

CI must cover at least:

- Default CLI composition without a custom handler or factory.
- Provider bootstrap and fail-closed behavior for incomplete metadata.
- Generic profiling and sensitive-path exclusion across unrelated repositories.
- Context bounds and data-classification routing.
- Proposal path validation and isolated workspace writes.
- Operator command allowlisting and non-zero command handling.
- Independent verifier and reviewer rejection paths.
- Lease loss before workspace, execution, and delivery side effects.
- Durable stage replay and workspace recovery after restart.
- Missing, pending, rejected, expired, and approved delivery policies.
- GitHub delivery reconciliation after ambiguous network failures.

CI must not require live model, GitHub, or Docker credentials. Tests should use
local repository fixtures and deterministic fake providers. Live provider
smoke tests must be opt-in and must never run on untrusted pull requests.

## Explicit non-goals

- Per-repository agent packages or factories.
- Automatic execution of arbitrary repository scripts.
- Treating an API key as repository, execution, or delivery authorization.
- Automatic pull-request merging.
- Inferring model quality, pricing, latency, context size, or capabilities.
- Bypassing the task state machine, lease ownership, or human approval.
