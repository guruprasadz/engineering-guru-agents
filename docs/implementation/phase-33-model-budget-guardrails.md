# Phase 33: model context and cost guardrails

## Goal

Add explicit per-invocation admission controls and auditable usage-cost estimates to the model gateway. The gateway remains the shared invocation boundary for all agents.

## Request controls

`ModelRequest` now supports:

- `max_input_tokens`: optional upper bound for estimated prompt tokens.
- `max_cost_usd`: optional estimated cost ceiling for one invocation.
- Existing `max_output_tokens`: reserved output budget.

Before calling a provider, the gateway estimates prompt size, checks the request input cap, checks estimated input plus reserved output against the selected model's declared context window, and estimates the maximum request cost using the model catalog's declared input/output rates. Requests that fail these checks are rejected before provider invocation.

## Usage accounting

After a successful call, the gateway calculates cost from provider-reported input and output token usage and the selected model's configured rates. It attaches that value to `ModelUsage.estimated_cost` and records whether provider-reported usage exceeded the requested cost ceiling.

The gateway does not fabricate provider usage. If a provider reports zero token counts, the calculated cost is zero and should be treated as unavailable/under-reported usage rather than proof that the request was free.

## Estimation limitations

The preflight token estimator is provider-neutral and byte-based. It is an admission heuristic, not a tokenizer and not a guarantee that a provider will accept the prompt. Provider-reported usage is authoritative for post-call accounting. For strict enforcement, a provider-specific tokenizer and a durable per-task budget ledger are future work.

## Validation

Tests verify input-budget rejection, context-window rejection, cost-budget rejection before network invocation, and post-call usage-cost calculation.
