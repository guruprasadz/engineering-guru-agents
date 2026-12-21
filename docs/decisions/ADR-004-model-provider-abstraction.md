# ADR-004: Capability-Based Model Routing Behind Provider Adapters

- **Status:** Proposed
- **Date:** 2026-12-21
- **Decision owners:** Project maintainers

## Context

The platform must support multiple model providers and model families. Different roles need different capabilities. Model availability, cost, latency, context size, structured output, tool support, privacy terms, and quality can change over time.

Hard-coding a provider/model name into an agent would couple product behavior to one vendor and make controlled fallback difficult.

## Decision

Define a provider-neutral model interface and route **capability requests**, not vendor-specific model identifiers, from agents.

A capability request may specify:
- Task/role category and required quality threshold.
- Input and output token/context requirements.
- Structured-output and tool-call requirements.
- Reasoning or coding capability needs.
- Latency target and cost ceiling.
- Data classification, residency, retention, and provider restrictions.
- Required modalities and supported protocol features.

The router applies hard filters first. A candidate that violates a privacy, capability, context, tool, or cost constraint is ineligible. Rank eligible candidates using measured evaluation quality, availability, latency, cost, and context fit.

Fallback is allowed only to a candidate that satisfies the same hard constraints. If no candidate qualifies, pause or fail with an explicit reason. Never silently relax privacy or tool requirements.

Record, where available:
- Provider and model identifier/version.
- Router and evaluation dataset/version.
- Selection reason and eligible alternatives.
- Request configuration and prompt/role contract version.
- Token usage, latency, retries, and cost.
- Structured-output validation outcome.

Keep provider-specific request/response formats inside adapters. Normalize errors into retryable, rate-limited, unavailable, invalid-request, safety-refusal, and permanent-failure categories. Preserve raw provider diagnostics only when policy permits and secrets are redacted.

Model selection is policy constrained. Agents may request a capability profile but may not choose a provider to bypass data-handling or budget rules.

## Evaluation strategy

Maintain a small versioned benchmark suite across supported languages and task types. Measure acceptance-criteria pass rate, patch quality, test effectiveness, review findings, latency, and cost. Do not rank models using anecdotal impressions alone.

Start with a small allowlisted provider/model set. Add candidates only after capability checks, data-handling review, and benchmark evaluation.

## Alternatives considered

### One provider and fixed model per role

Rejected as the long-term architecture. It is simple initially but creates lock-in and makes provider outages or model changes disruptive.

### Agents select any model directly

Rejected. It bypasses centralized cost, privacy, capability, and audit controls.

### Dynamic routing based only on price or latency

Rejected. Cheap or fast models may not satisfy quality or task constraints. Hard requirements and measured quality precede optimization.

## Consequences

### Positive

- Providers can be replaced without changing role contracts.
- Fallback is explicit and constrained.
- Model choices become auditable and measurable.
- Cost and latency can be optimized without weakening policy.

### Costs and constraints

- The router and evaluation harness are platform responsibilities.
- Provider feature differences require capability normalization.
- Benchmark maintenance is ongoing work.
- Model quality can vary even for the same model version; evaluation is evidence, not a guarantee.

## Revisit when

Reassess routing weights and provider support as benchmark evidence, workload mix, provider capabilities, and data-handling requirements evolve. A model change during an active task must be recorded and should be surfaced when it materially changes execution behavior.
