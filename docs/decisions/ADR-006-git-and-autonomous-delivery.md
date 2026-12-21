# ADR-006: Git Worktrees and Policy-Governed GitHub Delivery

- **Status:** Proposed
- **Date:** 2026-12-21
- **Decision owners:** Project maintainers

## Context

The platform must inspect repositories, create isolated changes, run verification, and deliver work through branches and pull requests. Some tasks may be eligible for automatic merge, while high-impact actions must require explicit human authorization.

Git is the source of truth for source history. Hosting-provider operations introduce remote side effects and must be reconciled after timeouts.

## Decision

Use the Git CLI through a controlled Git adapter for local repository operations. Use one task-scoped Git worktree per active task. Pin the source commit when the task is created. Do not silently retarget an active task when the base branch advances.

Use a GitHub adapter for hosting-specific operations such as pull request creation, review/status retrieval, and merge. Keep hosting APIs behind a provider interface so GitHub-specific behavior does not leak into workflow domain logic.

The delivery flow is:
1. Confirm the pinned source revision and authorized repository.
2. Create a task-scoped branch and worktree.
3. Apply changes only within the task workspace.
4. Run required verification and independent review.
5. Reconcile the local diff and commit identity.
6. Push the branch and create or update a pull request when policy allows.
7. Collect required CI, review, and status evidence.
8. Evaluate merge policy against current remote state.
9. Merge only when all configured conditions are satisfied; otherwise leave the PR open and report the blocker.

Automatic merge is conditional, not a default entitlement. At minimum, require:
- The PR head matches the verified commit.
- The base branch has not invalidated the verification assumptions; if it has advanced, rebase/update and re-run required checks.
- Required CI checks pass.
- Acceptance criteria have evidence and no mandatory check is skipped without an authorized waiver.
- No unresolved blocking review findings or change requests remain.
- Repository rules permit the operation.
- The action is within the task's granted policy scope.

Require explicit human approval for production deployment, repository rules/protection changes, changes to sensitive security controls, credential/secret operations, and other high-impact actions defined by policy. A conversational acknowledgement is not an approval record. Approval must bind to the action, target, scope, and content digest and must expire.

Treat branch creation, push, PR creation, and merge as external side effects. Before retrying after a timeout, query remote state and reconcile by branch name, commit SHA, PR identity, and operation identifier. Never assume a timeout means the remote operation failed.

Credentials are short-lived and scoped to the minimum repository permissions and operation. Do not give broad GitHub credentials to agents. The tool gateway obtains and injects credentials only after policy authorization.

## Alternatives considered

### Let agents run unrestricted GitHub CLI commands

Rejected. It bypasses centralized authorization, makes side effects difficult to audit, and can expose credentials.

### GitHub API for every local Git operation

Rejected. Local checkout, diff, worktree, and commit operations are naturally handled by Git. Hosting-specific operations belong in the GitHub adapter.

### Always merge automatically when CI is green

Rejected. CI alone does not prove acceptance criteria, independent review, scope authorization, or current-base validity.

### Never allow automatic merge

Not selected as a permanent rule. Low-risk, well-specified changes may be safely merged when all explicit policy conditions hold.

## Consequences

### Positive

- Git remains authoritative for source history.
- Worktrees isolate task changes.
- Hosting operations are auditable and replaceable.
- Automatic delivery is possible without granting agents unrestricted authority.

### Costs and constraints

- The platform must reconcile uncertain remote operations.
- Branch updates can invalidate prior verification and trigger re-verification.
- Repository-specific branch and review rules must be inspected.
- Policy configuration and approval UX are essential to safe autonomy.

## Revisit when

Add additional Git hosting providers only when required by target users. Revisit merge conditions using real task outcomes, escaped defects, review findings, and repository policy requirements. Production deployment remains a separate capability and approval boundary.
