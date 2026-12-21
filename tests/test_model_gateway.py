import json

import pytest
from pydantic import BaseModel

from engineering_guru.models.contracts import (
    ModelCapabilities,
    ModelDescriptor,
    ModelInvocationError,
    ModelMessage,
    ModelRequest,
    ModelRequirements,
    ModelResponse,
    ModelUsage,
    MessageRole,
    ProviderError,
    ProviderErrorKind,
)
from engineering_guru.models.gateway import ModelGateway
from engineering_guru.models.registry import ModelProviderRegistry
from engineering_guru.models.router import ModelRouter


class FakeProvider:
    provider_id = "fake"

    def __init__(self, failures=0):
        self.failures = failures
        self.calls = 0

    def generate(self, request, *, model_id, timeout_seconds):
        self.calls += 1
        if self.calls <= self.failures:
            raise ProviderError("temporary", ProviderErrorKind.TRANSIENT)
        return ModelResponse(
            content=json.dumps({"answer": "ok"}),
            provider_request_id="fake-request-1",
            usage=ModelUsage(input_tokens=10, output_tokens=2, total_tokens=12),
        )


class Answer(BaseModel):
    answer: str


def setup_gateway(provider, max_attempts=2):
    registry = ModelProviderRegistry()
    registry.register_model(ModelDescriptor(
        provider_id="fake",
        model_id="test-model",
        model_version="test-v1",
        capabilities=ModelCapabilities(
            context_window_tokens=8192,
            supports_structured_output=True,
            accepted_data_classifications=frozenset({"public", "internal"}),
        ),
        quality_score=0.8,
        benchmark_id="fixture-v1",
        input_cost_per_million_tokens=0.0,
        output_cost_per_million_tokens=0.0,
        typical_latency_ms=100,
    ))
    registry.register_provider(provider)
    router = ModelRouter(registry)
    return ModelGateway(registry, router, max_attempts=max_attempts)


def request():
    return ModelRequest(
        request_id="req-1",
        task_id="task-1",
        purpose="unit-test",
        messages=(ModelMessage(role=MessageRole.USER, content="hello"),),
        requirements=ModelRequirements(minimum_context_tokens=1024),
    )


def test_gateway_invokes_provider_and_records_metadata():
    gateway = setup_gateway(FakeProvider())
    response, record = gateway.invoke(request())
    assert response.provider_request_id == "fake-request-1"
    assert record.succeeded is True
    assert record.attempt_count == 1
    assert record.usage.total_tokens == 12
    assert record.selection.model_id == "test-model"


def test_gateway_retries_transient_errors_with_bounded_attempts():
    provider = FakeProvider(failures=1)
    response, record = setup_gateway(provider).invoke(request())
    assert response.content == '{"answer": "ok"}'
    assert provider.calls == 2
    assert record.attempt_count == 2


def test_gateway_does_not_retry_permanent_errors():
    class PermanentFailure(FakeProvider):
        def generate(self, request, *, model_id, timeout_seconds):
            self.calls += 1
            raise ProviderError("bad credentials", ProviderErrorKind.AUTHENTICATION)

    provider = PermanentFailure()
    with pytest.raises(ModelInvocationError):
        setup_gateway(provider, max_attempts=4).invoke(request())
    assert provider.calls == 1


def test_structured_response_validation():
    response = ModelResponse(content='{"answer":"valid"}')
    assert ModelGateway.validate_structured_response(response, Answer).answer == "valid"

    with pytest.raises(ValueError, match="did not satisfy"):
        ModelGateway.validate_structured_response(
            ModelResponse(content='{"unexpected":true}'), Answer
        )
