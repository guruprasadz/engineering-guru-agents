import pytest

from engineering_guru.models.bootstrap import ModelBootstrapError, build_model_gateway


def configured_environment():
    return {
        "OPENAI_API_KEY": "test-secret",
        "EGA_OPENAI_MODEL": "configured-model",
        "EGA_MODEL_VERSION": "configured-version",
        "EGA_MODEL_BENCHMARK_ID": "internal-eval-2026-12",
        "EGA_MODEL_QUALITY_SCORE": "0.8",
        "EGA_MODEL_CONTEXT_WINDOW": "32000",
        "EGA_MODEL_STRUCTURED_OUTPUT": "true",
        "EGA_MODEL_TOOL_CALLING": "false",
        "EGA_MODEL_SYSTEM_MESSAGES": "true",
        "EGA_MODEL_REASONING_EFFORTS": "low,medium",
        "EGA_MODEL_ACCEPTED_CLASSIFICATIONS": "public,internal",
        "EGA_MODEL_INPUT_COST_PER_MILLION": "1.0",
        "EGA_MODEL_OUTPUT_COST_PER_MILLION": "4.0",
        "EGA_MODEL_TYPICAL_LATENCY_MS": "1200",
    }


def test_bootstrap_registers_only_explicit_provider_and_model():
    registry, gateway = build_model_gateway(configured_environment())

    assert len(registry.list_models()) == 1
    descriptor = registry.get_model("openai", "configured-model")
    assert descriptor.capabilities.context_window_tokens == 32000
    assert descriptor.capabilities.supports_structured_output
    assert descriptor.capabilities.accepted_data_classifications == {"public", "internal"}
    assert registry.get_provider("openai").provider_id == "openai"
    assert gateway is not None


@pytest.mark.parametrize(
    "missing",
    [
        "OPENAI_API_KEY",
        "EGA_OPENAI_MODEL",
        "EGA_MODEL_VERSION",
        "EGA_MODEL_BENCHMARK_ID",
        "EGA_MODEL_CONTEXT_WINDOW",
        "EGA_MODEL_ACCEPTED_CLASSIFICATIONS",
        "EGA_MODEL_INPUT_COST_PER_MILLION",
        "EGA_MODEL_OUTPUT_COST_PER_MILLION",
        "EGA_MODEL_TYPICAL_LATENCY_MS",
    ],
)
def test_bootstrap_fails_closed_when_required_configuration_is_missing(missing):
    env = configured_environment()
    del env[missing]

    with pytest.raises(ModelBootstrapError, match="Missing required"):
        build_model_gateway(env)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("EGA_MODEL_CONTEXT_WINDOW", "0"),
        ("EGA_MODEL_TYPICAL_LATENCY_MS", "-1"),
        ("EGA_MODEL_QUALITY_SCORE", "1.1"),
        ("EGA_MODEL_INPUT_COST_PER_MILLION", "-0.1"),
        ("EGA_MODEL_ACCEPTED_CLASSIFICATIONS", "public,top-secret"),
        ("EGA_MODEL_STRUCTURED_OUTPUT", "yes"),
        ("EGA_MODEL_TOOL_CALLING", "sometimes"),
    ],
)
def test_bootstrap_rejects_invalid_or_unknown_metadata(key, value):
    env = configured_environment()
    env[key] = value

    with pytest.raises(ModelBootstrapError):
        build_model_gateway(env)


def test_bootstrap_does_not_expose_api_key_in_model_catalog():
    registry, _ = build_model_gateway(configured_environment())
    descriptor = registry.list_models()[0]

    assert "test-secret" not in descriptor.model_dump_json()
