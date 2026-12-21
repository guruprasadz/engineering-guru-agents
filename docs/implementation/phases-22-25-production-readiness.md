# Phases 22–25 — Review, delivery, integration testing, and operations

## Phase 22 — Independent verification and review

The existing `VerificationAgent` evaluates every acceptance criterion against
independently collected command results. A passing report is rejected if any
command failed, any criterion failed, or unresolved findings remain. The
pipeline then invokes a separate review callback. Verification and review are
distinct gates; a model's implementation summary is not evidence of success.

The Phase 21 adapter supplies bounded command evidence. The operator's pipeline
composition must pass this evidence to the verifier and must not let the
implementation agent author its own exit codes.

## Phase 23 — GitHub delivery

The existing `GitHubDeliveryService` owns policy-gated branch push and pull
request creation. Merge eligibility checks the verified head and base commits,
required successful CI checks, current approving reviews, complete acceptance
evidence, absence of blocking findings, and a separate policy approval.
Automatic merging is not enabled by the autonomous pipeline.

Delivery callbacks must reconcile ambiguous network failures by querying
GitHub for an existing pull request for the exact repository, head branch, and
base branch before retrying creation. Use the pipeline stage idempotency key
as the local reconciliation key; GitHub and the local journal do not share a
transaction.

## Phase 24 — Real-repository integration tests

The repository includes component and pipeline integration tests. For a
real-repository trial, use a disposable clone or test repository, a dedicated
GitHub App/token with least-privilege repository permissions, and an isolated
Docker host. Start with a harmless task that creates a small test and never
grants merge approval. Verify restart recovery, lease takeover, failed CI,
review rejection, and duplicate delivery reconciliation before expanding scope.

## Phase 25 — Operational readiness

### Required operator controls

- Store provider and GitHub credentials in a secret manager or protected
  environment injection. Never put credentials in task objectives, prompts,
  repository files, or command output.
- Configure only approved digest-pinned execution images.
- Use a dedicated worker identity and persistent database/artifact/workspace
  volumes. Back up the database and artifact store together.
- Restrict outbound network access from workers. The default Docker execution
  network is disabled.
- Monitor worker lease expiry, retry counts, blocked tasks, provider errors,
  command durations, and delivery reconciliation failures.
- Keep merge approval, branch protection, and production deployment outside
  autonomous model authority.

### Real project smoke test

1. Install the package and run `ega diagnostics --require-docker`.
2. Register a disposable repository and create a narrowly scoped task.
3. Move the task through discovery, specification, planning, and READY using
   the documented optimistic state transitions.
4. Start one worker with an operator-owned `PipelineServices` factory.
5. Inspect the worktree, command evidence, review result, and pull request.
6. Confirm that no pull request is merged without a separate human approval.

The platform provides extension points, not a turnkey hosted deployment. A
production service factory, model catalog metadata, GitHub credentials,
execution image, and repository-specific verification policy remain explicit
operator responsibilities.
