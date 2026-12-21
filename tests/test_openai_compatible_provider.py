import json

import pytest

from engineering_guru.models.contracts import (
    DataClassification, ModelMessage, ModelRequest, ModelRequirements,
    MessageRole, ProviderError, ProviderErrorKind,
)
from engineering_guru.models.openai_compatible import OpenAICompatibleProvider


class FakeTransport:
    def __init__(self, status=200, payload=None, headers=None):
        self.status = status
        self.payload = payload or {}
        self.headers = headers or {}
        self.calls = []

    def request(self, url, headers, body, timeout_seconds):
        self.calls.append((url, headers, json.loads(body), timeout_seconds))
        return self.status, json.dumps(self.payload).encode(), self.headers


def request(**kwargs):
    return ModelRequest(
        request_id="req-1",
        task_id="task-1",
        purpose="test",
        messages=(ModelMessage(role=MessageRole.USER, content="hello"),),
        requirements=ModelRequirements(
            minimum_context_tokens=100,
            data_classification=DataClassification.INTERNAL,
        ),
        **kwargs,
    )


def test_provider_normalizes_completion_usage_and_tool_calls():
    transport = FakeTransport(payload={
        "id": "provider-123",
        "model": "test-model",
        "choices": [{
            "message": {
                "content": None,
                "tool_calls": [{
                    "id": "call-1",
                    "function": {"name": "inspect", "arguments": "{\\"path\\":\\"src\\"}"},
                }],
            },
            "finish_reason": "tool_calls",
        }],
        "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
    })
    provider = OpenAICompatibleProvider(
        provider_id="test", base_url="https://models.example/v1",
        api_key="secret", transport=transport,
    )
    result = provider.generate(request(), model_id="test-model", timeout_seconds=7)
    assert provider.provider_id == "test"
    assert result.content == ""
    assert result.tool_calls[0].name == "inspect"
    assert result.usage.total_tokens == 20
    assert result.provider_request_id == "provider-123"
    assert transport.calls[0][0] == "https://models.example/v1/chat/completions"
    assert transport.calls[0][1]["Authorization"] == "Bearer secret"


def test_json_mode_is_requested_for_structured_agent_output():
    transport = FakeTransport(payload={
        "choices": [{"message": {"content": "{\\"ok\\":true}"}, "finish_reason": "stop"}],
    })
    provider = OpenAICompatibleProvider(
        provider_id="test", base_url="https://models.example/v1", transport=transport,
    )
    result = provider.generate(
        request(response_schema_name="Result"), model_id="m", timeout_seconds=2,
    )
    assert transport.calls[0][2]["response_format"] == {"type": "json_object"}
    assert result.content == '{"ok":true}'


@pytest.mark.parametrize(("status", "kind"), [
    (401, ProviderErrorKind.AUTHENTICATION),
    (403, ProviderErrorKind.PERMISSION),
    (429, ProviderErrorKind.RATE_LIMITED),
    (500, ProviderErrorKind.TRANSIENT),
    (400, ProviderErrorKind.INVALID_REQUEST),
])
def test_http_errors_are_classified(status, kind):
    transport = FakeTransport(
        status=status, payload={"error": {"message": "failure"}},
        headers={"Retry-After": "3"},
    )
    provider = OpenAICompatibleProvider(
        provider_id="test", base_url="https://models.example/v1", transport=transport,
    )
    with pytest.raises(ProviderError) as error:
        provider.generate(request(), model_id="m", timeout_seconds=2)
    assert error.value.kind == kind
    if status == 429:
        assert error.value.retry_after_seconds == 3


@pytest.mark.parametrize("url", [
    "http://models.example/v1", "https://user:pass@models.example/v1",
    "https://models.example/v1?token=x",
])
def test_endpoint_rejects_insecure_or_credential_bearing_urls(url):
    with pytest.raises(ValueError):
        OpenAICompatibleProvider(provider_id="test", base_url=url)


def test_local_http_endpoint_is_allowed_for_local_model_servers():
    provider = OpenAICompatibleProvider(
        provider_id="local", base_url="http://localhost:11434/v1",
    )
    assert provider.provider_id == "local"
