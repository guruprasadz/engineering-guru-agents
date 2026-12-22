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


def setup_gateway(provider, max_attempts=2, *, input_cost=0.0, output_cost=0.0):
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
        input_cost_per_million_tokens=input_cost,
        output_cost_per_million_tokens=output_cost,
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


def test_gateway_rejects_input_budget_before_provider_call():
    provider = FakeProvider()
    gateway = setup_gateway(provider)
    bounded = request().model_copy(update={"max_input_tokens": 1})
    with pytest.raises(ValueError, match="max_input_tokens"):
        gateway.invoke(bounded)
    assert provider.calls == 0


def test_gateway_rejects_context_window_overflow_before_provider_call():
    provider = FakeProvider()
    gateway = setup_gateway(provider)
    oversized = request().model_copy(update={
        "messages": (ModelMessage(role=MessageRole.USER, content="x" * 30_000),)
    })
    with pytest.raises(ValueError, match="context window"):
        gateway.invoke(oversized)
    assert provider.calls == 0


def test_gateway_rejects_estimated_cost_over_budget_before_provider_call():
    provider = FakeProvider()
    gateway = setup_gateway(provider, input_cost=1000.0, output_cost=1000.0)
    bounded = request().model_copy(update={"max_cost_usd": 0.001})
    with pytest.raises(ValueError, match="max_cost_usd"):
        gateway.invoke(bounded)
    assert provider.calls == 0


def test_gateway_records_cost_from_provider_reported_usage():
    gateway = setup_gateway(FakeProvider(), input_cost=2.0, output_cost=4.0)
    response, record = gateway.invoke(request())
    assert response.usage.estimated_cost == pytest.approx((10 * 2 + 2 * 4) / 1_000_000)
    assert record.usage.estimated_cost == response.usage.estimated_cost
    assert record.budget_exceeded is False
