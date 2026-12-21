from engineering_guru.models.contracts import (
    DataClassification,
    ModelCapabilities,
    ModelDescriptor,
    ModelRequirements,
    NoEligibleModelError,
)
from engineering_guru.models.registry import ModelProviderRegistry
from engineering_guru.models.router import ModelRouter


def descriptor(
    provider: str,
    model: str,
    *,
    quality: float = 0.8,
    latency: int = 500,
    cost: float = 1.0,
    context: int = 16_000,
    structured: bool = True,
    tools: bool = True,
    data_classes=frozenset({DataClassification.PUBLIC, DataClassification.INTERNAL}),
):
    return ModelDescriptor(
        provider_id=provider,
        model_id=model,
        model_version="v1",
        capabilities=ModelCapabilities(
            context_window_tokens=context,
            supports_structured_output=structured,
            supports_tool_calling=tools,
            reasoning_efforts=frozenset({"high", "medium"}),
            accepted_data_classifications=data_classes,
        ),
        quality_score=quality,
        benchmark_id="coding-benchmark-2026-01",
        input_cost_per_million_tokens=cost,
        output_cost_per_million_tokens=cost * 2,
        typical_latency_ms=latency,
    )


def test_router_filters_hard_requirements_before_ranking():
    registry = ModelProviderRegistry()
    registry.register_model(descriptor("cheap", "small", context=4_000, quality=0.99))
    registry.register_model(descriptor("strong", "large", context=32_000, quality=0.90))
    selection = ModelRouter(registry).select(
        ModelRequirements(minimum_context_tokens=20_000, structured_output=True)
    )
    assert (selection.provider_id, selection.model_id) == ("strong", "large")
    assert "hard requirements" in selection.selection_reason


def test_router_never_relaxes_privacy_requirements():
    registry = ModelProviderRegistry()
    registry.register_model(descriptor(
        "public-only", "model",
        data_classes=frozenset({DataClassification.PUBLIC}),
    ))
    try:
        ModelRouter(registry).select(ModelRequirements(
            minimum_context_tokens=100,
            data_classification=DataClassification.CONFIDENTIAL,
        ))
    except NoEligibleModelError:
        pass
    else:
        raise AssertionError("Expected strict privacy filtering")


def test_router_rejects_unavailable_and_unsupported_models():
    registry = ModelProviderRegistry()
    model = descriptor("provider", "model", tools=False)
    registry.register_model(model.model_copy(update={"available": False}))
    registry.register_model(descriptor("provider", "no-tools", tools=False))
    try:
        ModelRouter(registry).select(
            ModelRequirements(minimum_context_tokens=100, tool_calling=True)
        )
    except NoEligibleModelError:
        pass
    else:
        raise AssertionError("Expected no eligible model")
