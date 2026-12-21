"""Environment-driven bootstrap for explicitly configured model providers.

Credentials are read only into the provider adapter. Model evaluation and capability
metadata must be supplied by the operator; this module deliberately invents none.
"""
from __future__ import annotations

import os
from collections.abc import Mapping

from engineering_guru.models.contracts import (
    DataClassification,
    ModelCapabilities,
    ModelDescriptor,
)
from engineering_guru.models.gateway import ModelGateway
from engineering_guru.models.openai_compatible import OpenAICompatibleProvider
from engineering_guru.models.registry import ModelProviderRegistry
from engineering_guru.models.router import ModelRouter


class ModelBootstrapError(ValueError):
    """The process environment does not contain a safe, complete model configuration."""


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ModelBootstrapError(f"Missing required model configuration: {name}.")
    if any(character in value for character in "\r\n\0"):
        raise ModelBootstrapError(f"Invalid control character in model configuration: {name}.")
    return value


def _positive_int(env: Mapping[str, str], name: str) -> int:
    raw = _required(env, name)
    try:
        value = int(raw)
    except ValueError as exc:
        raise ModelBootstrapError(f"{name} must be a positive integer.") from exc
    if value <= 0:
        raise ModelBootstrapError(f"{name} must be a positive integer.")
    return value


def _non_negative_float(env: Mapping[str, str], name: str) -> float:
    raw = _required(env, name)
    try:
        value = float(raw)
    except ValueError as exc:
        raise ModelBootstrapError(f"{name} must be a non-negative number.") from exc
    if not 0 <= value < float("inf"):
        raise ModelBootstrapError(f"{name} must be a finite non-negative number.")
    return value


def _boolean(env: Mapping[str, str], name: str, *, default: bool | None = None) -> bool:
    raw = env.get(name)
    if raw is None and default is not None:
        return default
    if raw is None:
        raise ModelBootstrapError(f"Missing required model configuration: {name}.")
    normalized = raw.strip().lower()
    if normalized not in {"true", "false"}:
        raise ModelBootstrapError(f"{name} must be either 'true' or 'false'.")
    return normalized == "true"


def _classifications(env: Mapping[str, str]) -> frozenset[DataClassification]:
    raw = _required(env, "EGA_MODEL_ACCEPTED_CLASSIFICATIONS")
    try:
        values = frozenset(DataClassification(item.strip()) for item in raw.split(",") if item.strip())
    except ValueError as exc:
        raise ModelBootstrapError(
            "EGA_MODEL_ACCEPTED_CLASSIFICATIONS contains an unknown classification."
        ) from exc
    if not values:
        raise ModelBootstrapError("At least one accepted data classification is required.")
    return values


def build_model_gateway(
    env: Mapping[str, str] | None = None,
) -> tuple[ModelProviderRegistry, ModelGateway]:
    """Build a gateway from one explicitly configured OpenAI-compatible model.

    Required metadata is operator-owned and intentionally verbose. In particular,
    quality score, benchmark identifier, prices, latency, context size, and accepted
    classifications are not inferred from a model name or API key.
    """
    values = os.environ if env is None else env
    api_key = _required(values, "OPENAI_API_KEY")
    model_id = _required(values, "EGA_OPENAI_MODEL")
    model_version = _required(values, "EGA_MODEL_VERSION")
    benchmark_id = _required(values, "EGA_MODEL_BENCHMARK_ID")
    try:
        quality = float(_required(values, "EGA_MODEL_QUALITY_SCORE"))
    except ValueError as exc:
        raise ModelBootstrapError("EGA_MODEL_QUALITY_SCORE must be between 0 and 1.") from exc
    if not 0 <= quality <= 1:
        raise ModelBootstrapError("EGA_MODEL_QUALITY_SCORE must be between 0 and 1.")

    descriptor = ModelDescriptor(
        provider_id="openai",
        model_id=model_id,
        model_version=model_version,
        capabilities=ModelCapabilities(
            context_window_tokens=_positive_int(values, "EGA_MODEL_CONTEXT_WINDOW"),
            supports_structured_output=_boolean(values, "EGA_MODEL_STRUCTURED_OUTPUT"),
            supports_tool_calling=_boolean(values, "EGA_MODEL_TOOL_CALLING"),
            supports_system_messages=_boolean(values, "EGA_MODEL_SYSTEM_MESSAGES", default=True),
            reasoning_efforts=frozenset(
                item.strip() for item in values.get("EGA_MODEL_REASONING_EFFORTS", "").split(",")
                if item.strip()
            ),
            accepted_data_classifications=_classifications(values),
        ),
        quality_score=quality,
        benchmark_id=benchmark_id,
        input_cost_per_million_tokens=_non_negative_float(
            values, "EGA_MODEL_INPUT_COST_PER_MILLION"
        ),
        output_cost_per_million_tokens=_non_negative_float(
            values, "EGA_MODEL_OUTPUT_COST_PER_MILLION"
        ),
        typical_latency_ms=_positive_int(values, "EGA_MODEL_TYPICAL_LATENCY_MS"),
    )
    provider = OpenAICompatibleProvider(
        provider_id="openai",
        base_url=values.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        api_key=api_key,
    )
    registry = ModelProviderRegistry()
    registry.register_provider(provider)
    registry.register_model(descriptor)
    return registry, ModelGateway(registry, ModelRouter(registry))
