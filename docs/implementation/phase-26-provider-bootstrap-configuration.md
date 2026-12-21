# Phase 26 implementation slice — provider bootstrap

This change adds the first executable part of the generic default-runtime work:
an environment-driven OpenAI-compatible provider bootstrap.

## Configuration

The worker process must receive credentials through its environment or a secret
manager. The API key is passed only to the in-memory provider adapter. It is not
included in model descriptors, persisted state, or log messages.

Required variables:

| Variable | Meaning |
|---|---|
| `OPENAI_API_KEY` | OpenAI API credential |
| `EGA_OPENAI_MODEL` | Explicit model identifier sent to the API |
| `EGA_MODEL_VERSION` | Operator-maintained model version label |
| `EGA_MODEL_BENCHMARK_ID` | Evaluation run or benchmark identifier |
| `EGA_MODEL_QUALITY_SCORE` | Measured quality score in [0, 1] |
| `EGA_MODEL_CONTEXT_WINDOW` | Verified context-window size |
| `EGA_MODEL_STRUCTURED_OUTPUT` | Verified `true` or `false` |
| `EGA_MODEL_TOOL_CALLING` | Verified `true` or `false` |
| `EGA_MODEL_ACCEPTED_CLASSIFICATIONS` | Comma-separated classification allowlist |
| `EGA_MODEL_INPUT_COST_PER_MILLION` | Configured input price |
| `EGA_MODEL_OUTPUT_COST_PER_MILLION` | Configured output price |
| `EGA_MODEL_TYPICAL_LATENCY_MS` | Measured typical latency |

Optional variables:

- `OPENAI_BASE_URL` defaults to `https://api.openai.com/v1`.
- `EGA_MODEL_SYSTEM_MESSAGES` defaults to `true`.
- `EGA_MODEL_REASONING_EFFORTS` is a comma-separated list and defaults to empty.

The bootstrap entry point is
`engineering_guru.models.bootstrap.build_model_gateway()`. It returns the
in-memory provider registry and gateway. Tests can pass an explicit mapping to
avoid process-global environment changes.

## Deliberate constraints

An API key alone is not enough to register a routable model. The existing router
requires evaluation and capability metadata. This bootstrap requires that data
to be supplied explicitly rather than guessing context size, prices, latency,
quality, or privacy eligibility from a model name.

The built-in generic worker composition now consumes this bootstrap when
neither `--handler` nor `--pipeline-services-factory` is supplied. See the
[Phase 26 runtime guide](phase-26-generic-default-runtime.md) for the complete
runtime configuration and approval workflow. The legacy extension paths remain
available.
