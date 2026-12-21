# Phase 5: Model Provider Abstraction

## Objective

Introduce a provider-neutral model invocation boundary and a capability-first router. Agent roles will depend on this boundary rather than SDKs or provider-specific model identifiers.

## Scope delivered

- Immutable Pydantic contracts for requests, messages, capabilities, model catalog entries, selections, responses, tool-call envelopes, usage, and invocation audit records.
- A provider protocol with bounded request timeouts.
- An in-memory catalog and adapter registry.
- A deterministic router that filters hard requirements before ranking eligible models.
- A gateway with bounded retries for transient, rate-limit, and timeout errors.
- Structured JSON response validation against caller-supplied Pydantic schemas.
- Fake-provider tests for routing, privacy constraints, retries, metadata, and schema validation.

## Routing policy

Hard filters include availability, context-window capacity, structured-output support, tool-calling support, requested reasoning effort, accepted data classification, maximum latency, and maximum estimated cost.

Only eligible candidates are ranked. The current baseline score is quality 60%, relative latency 20%, and estimated cost 20%. Quality values must be tied to a named benchmark. These weights are configuration policy, not universal truths; production routing needs benchmark calibration and workload-specific evaluation.

The cost ceiling is applied to the higher of the model's published input and output price per million tokens. Ranking uses the mean of those two rates. This is a coarse catalog-level comparison, not a request-specific billing estimate. Provider prices and benchmark results must be refreshed and versioned before production use.

## Reliability behavior

- Provider adapters receive an explicit timeout.
- Retries are bounded to at most five attempts and apply only to transient, rate-limit, and timeout categories.
- Authentication, permission, and invalid-request failures are not retried.
- No silent provider fallback occurs after a request has started. A new selection requires an explicit new invocation and must preserve all hard requirements.
- Retry-after metadata is preserved in the provider error contract; backoff scheduling is intentionally deferred until the asynchronous worker/runtime phase.

## Security and trust boundaries

- No provider SDK or API key is required in this phase.
- Credentials belong inside concrete provider adapters and must never be stored in request metadata or logs.
- Tool calls are returned as inert structured data. This module never dispatches tools.
- The router does not infer that a model is safe for a classification. It relies on explicit catalog metadata supplied by an operator/evaluation process.
- A model's structured output is untrusted until validated against a schema and then checked by application policy.

## Explicitly deferred

- Real OpenAI, Anthropic, or other provider adapters.
- API-key configuration and secret management.
- Persistent model catalog, evaluation results, and model-run records.
- Streaming, cancellation, async concurrency, quotas, and distributed rate limiting.
- Prompt templates, agent orchestration, and tool execution.
- Automated model quality evaluation and live price discovery.

## Validation

Run:

    pytest tests/test_model_routing.py tests/test_model_gateway.py

Then run the full suite:

    pytest

The fake provider is deterministic and requires no network access or credentials.
