# Phase 12: Policy Engine and Human Approvals

## Security boundary

Agents can request capabilities but cannot grant them. The application/control plane evaluates a deterministic policy. A model response, task plan, or tool argument is never authorization.

## Default capability policy

| Capability | Default |
|---|---|
| Repository read, workspace write, command execution, dependency install | Allow within the isolated execution provider |
| Git branch creation, pull request creation | Allow |
| Merge, CI modification | Require an explicit, task/resource-bound human approval |
| Repository settings changes, secret reads, production deployment | Deny |

This is a conservative first policy, not a substitute for provider-side permissions, OS/container isolation, or authenticated user identity.

## Approval lifecycle

An approval request is bound to a task, exact capability, resource identifier, requester, reason, idempotency key, and expiry. Only a different actor can approve or reject it. A decision is immutable after it leaves pending. Expired approvals fail closed. Authorization requires the approval to match the exact task, capability, and resource.

## Audit

Every authorization evaluation is persisted with actor, resource, policy version, effect, result, reason, and optional approval reference. Approval requests and decisions are persisted separately.

## Boundaries and operational requirements

- Callers must authenticate actors and enforce authorization on every execution/delivery boundary. Actor strings in this library are audit identities, not authentication.
- Provider tokens must independently be scoped to the approved operation.
- Default allow for isolated command execution assumes the caller uses the restricted execution provider; never execute on the control-plane host.
- Policy defaults are code-defined in this phase. Configurable policy administration, role mapping, SSO, organization-level policy distribution, and approval notifications are future work.
- No approval can override an explicit deny.
