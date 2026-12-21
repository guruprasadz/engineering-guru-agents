# Phase 13: GitHub Branch and Pull Request Delivery

## Implemented boundary

- GitHub REST adapter for pull request creation, retrieval, check-run retrieval, review retrieval, and conditional merge.
- Git push adapter injects a short-lived token through process environment Git configuration, not the remote URL or command arguments.
- Branch pushes and pull request creation pass through the Phase 12 policy engine.
- Merge requires an exact task-bound approval plus verified head/base commit identities, complete acceptance evidence, zero blocking findings, all named required checks passing, and at least one current approving review with no current change request.
- Merge API includes the expected head SHA to close the time-of-check/time-of-use race on the PR head.

## Reconciliation

A network timeout does not prove that a remote write failed. A timed-out push or PR creation must be reconciled by querying the remote branch/PR state before retrying. The adapter deliberately does not blindly retry side effects.

## Security limitations

- The caller must authenticate actors and supply short-lived, repository-scoped GitHub tokens.
- Repository and branch protection rules remain authoritative at GitHub.
- CI check names and acceptance evidence are supplied by the workflow coordinator; production deployment is not implemented.
- Review retrieval uses GitHub review submissions; organization-specific rulesets, required reviewers, CODEOWNERS, merge queues, and check-suite policy need further integration.
- This adapter does not create commits or mutate workspace files.
