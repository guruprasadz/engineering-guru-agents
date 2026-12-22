# Phase 28 — Private GitHub repository access

## Objective

Allow the generic repository profiler and worker to inspect private GitHub
repositories without mixing repository credentials with operator identity or
pull-request delivery credentials.

## Configuration

Set `EGA_GITHUB_READ_TOKEN` to a dedicated, read-only GitHub credential. A
fine-grained personal access token should be limited to the selected repository
and grant only the **Contents: read-only** permission. A GitHub App installation
token with equivalent repository selection and permissions is also supported.
Prefer short-lived installation tokens in production and refresh them through
the deployment's secret manager.

The read token is independent from:

- `EGA_GITHUB_OAUTH_CLIENT_SECRET` and the operator OAuth session, which
  authenticate humans for policy approvals.
- `GITHUB_TOKEN`, which is used by the delivery adapter to push branches and
  create pull requests.

Do not reuse an operator token or a write-capable delivery token for repository
inspection.

## Behavior

The repository reader accepts the token only for `github.com`. Git receives
the credential through transient child-process configuration in the process
environment. The token is not embedded in the repository URL, Git arguments,
project records, profiles, task events, or logs. Git terminal prompting remains
disabled, and the reader continues to restrict protocols and suppress hooks.

Both `ega project create` and `ega project inspect` use the configured
read-only token. The default worker uses the same credential for profiling,
initial cache clone, and fetching the pinned profile commit. Public GitHub
repositories continue to work without a token. GitLab and Bitbucket behavior
is unchanged.

## Example

```bash
export EGA_GITHUB_READ_TOKEN="github-read-only-credential"
ega project create --name private-service \
  --repository https://github.com/acme/private-service
```

For production, inject this value from a secret manager rather than storing it
in shell startup files or a checked-in environment file.

## Security boundaries

- The token is accepted only for GitHub HTTPS repository operations.
- The token must be repository-scoped and read-only. The application cannot
  independently prove the permission set of an arbitrary token; configure it
  correctly at GitHub.
- The credential is passed to Git through child-process environment variables,
  not a URL or command-line argument.
- Operator authentication and delivery authorization remain separate.
- No private source files or credentials are written into the profile.
- This phase does not add GitHub organization membership checks or broaden
  repository permissions.

## Validation

Unit tests verify the generated Git authentication header, host restriction,
and rejection of control characters. CI must run the complete test suite and
Ruff across the supported Python matrix. Live private-repository tests remain
opt-in and require an explicitly configured disposable private repository.
