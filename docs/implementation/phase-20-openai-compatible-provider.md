# Phase 20: OpenAI-compatible model provider

## Scope

Adds a concrete, dependency-free adapter for the widely implemented Chat Completions
HTTP contract. It can connect to hosted HTTPS providers and local compatible model
servers. The adapter implements the existing `ModelProvider` protocol and returns
only normalized platform contracts.

## Behavior

- Sends role/content messages to `/chat/completions`.
- Requests JSON-object output when the caller supplies a structured response schema name.
- Normalizes text, proposed tool calls, token usage, request ID, model, and finish reason.
- Classifies authentication, permission, invalid-request, timeout, rate-limit, and transient errors.
- Honors numeric or HTTP-date `Retry-After` values as metadata for the gateway.
- Uses bounded standard-library HTTP and response-size limits.
- Never executes tool calls. They remain data for a separately authorized executor.
- Never places API credentials in URLs or error messages.

## Security

Remote endpoints must use HTTPS. Plain HTTP is permitted only for loopback hosts
(`localhost`, `127.0.0.1`, or `::1`) for local inference servers. The API key is
sent only in the Authorization header. The provider has no filesystem, shell, or
repository access.

## Configuration example

```python
from engineering_guru.models.openai_compatible import OpenAICompatibleProvider
from engineering_guru.models.registry import ModelProviderRegistry

registry = ModelProviderRegistry()
provider = OpenAICompatibleProvider(
    provider_id="hosted",
    base_url="https://api.openai.com/v1",
    api_key=os.environ["MODEL_API_KEY"],
)
registry.register_provider(provider)
```

The model catalog remains an explicit operator responsibility. Register a
`ModelDescriptor` with measured benchmark metadata and capabilities before routing
requests through `ModelGateway`. Do not invent cost, quality, or context-window values.

## Validation

Tests cover normalized responses, tool-call data, JSON mode, typed HTTP errors,
retry metadata, endpoint validation, and local loopback inference. CI runs the
repository's full Python-version matrix and Ruff lint gate.
