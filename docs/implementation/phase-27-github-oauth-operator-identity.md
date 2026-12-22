# Phase 27 — GitHub OAuth operator identity

## Objective

Replace caller-supplied policy approval identities with identities verified against
GitHub. A policy command must derive its actor from an OAuth access token and must
not accept a username argument as proof of identity.

## OAuth application setup

Create a GitHub OAuth App under the operator's GitHub account or organization.
Configure this exact callback URL:

`http://127.0.0.1:8765/oauth/github/callback`

Configure the following environment variables in the operator's shell:

- `EGA_GITHUB_OAUTH_CLIENT_ID`: OAuth App client ID.
- `EGA_GITHUB_OAUTH_CLIENT_SECRET`: OAuth App client secret.
- `EGA_GITHUB_ALLOWED_OPERATORS`: comma-separated GitHub logins permitted to
  request or decide policy approvals.

The callback is restricted to the loopback interface. The OAuth authorization
request asks only for the `read:user` scope. It uses a cryptographically random
state value and rejects callbacks with a mismatched state. The authorization code
is exchanged by the CLI, and the resulting token is used to query GitHub's
authenticated `/user` endpoint.

## Operator commands

Install the application and its secure credential-store dependency:

```bash
pip install -e .
ega auth login
ega auth whoami
```

The browser opens GitHub's authorization page. If the browser does not open
automatically, copy the URL printed by the CLI into a browser on the same
machine. The callback listener accepts connections only from 127.0.0.1.

Policy approval commands now derive the actor from the verified GitHub account:

```bash
ega policy approval-request --task-id TASK_ID --reason "Reviewed proposed change"
ega policy approval-decide --approval-id APPROVAL_ID --decision approve --reason "Approved after review"
```

The requester and approver must be different GitHub accounts. Both accounts must
be included in `EGA_GITHUB_ALLOWED_OPERATORS`. The policy engine continues to
enforce task, capability, resource, expiry, and separation-of-duties checks.

To remove the local credential:

```bash
ega auth logout
```

## Credential handling

The OAuth access token is stored through Python keyring in the operating
system's credential store. The implementation fails closed when no usable
credential-store backend is available. It does not write the access token to
the application database, project files, logs, or a plaintext configuration
file. The OAuth client secret remains an operator-managed environment secret.

The CLI verifies the stored token with GitHub on every privileged policy
operation. The resulting login and numeric GitHub user ID are derived from
GitHub's response, not from command-line arguments. The configured allowlist is
checked case-insensitively.

## Security boundaries and operational notes

- The OAuth callback is a local HTTP listener bound to 127.0.0.1. OAuth state
  protects the authorization response against login CSRF.
- The local listener uses a fixed port. Ensure port 8765 is available and
  register the exact callback URL in the OAuth App settings.
- The OAuth App client secret must be protected as a deployment secret.
- GitHub OAuth Apps do not provide organization-membership authorization by
  themselves in this implementation. The explicit login allowlist is the
  authorization boundary.
- The token is checked against GitHub for each policy operation. Revoking the
  token in GitHub invalidates subsequent operations.
- `ega auth logout` removes the local keyring entry. It does not revoke the
  token at GitHub.
- Existing policy records retain their historical actor strings. New requests
  and decisions record verified GitHub logins.
- This is an operator CLI authentication flow, not a multi-user hosted web
  identity service. A future hosted control plane should use a server-side
  OAuth callback, encrypted server-side token/session storage, CSRF-protected
  browser sessions, and organization/team authorization.

## Validation

The unit tests cover verified identity lookup, allowlist enforcement, missing
sessions, and callback URL restrictions. CI is the execution authority for the
full Python-version test matrix.
