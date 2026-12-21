"""Capability-first model routing with deterministic ranking."""

from engineering_guru.models.contracts import (
    ModelDescriptor,
    ModelRequirements,
    ModelSelection,
    NoEligibleModelError,
)
from engineering_guru.models.registry import ModelProviderRegistry


class ModelRouter:
    def __init__(self, registry: ModelProviderRegistry) -> None:
        self._registry = registry

    @staticmethod
    def _eligible(model: ModelDescriptor, req: ModelRequirements) -> bool:
        caps = model.capabilities
        if not model.available:
            return False
        if caps.context_window_tokens < req.minimum_context_tokens:
            return False
        if req.structured_output and not caps.supports_structured_output:
            return False
        if req.tool_calling and not caps.supports_tool_calling:
            return False
        if req.reasoning_effort and req.reasoning_effort not in caps.reasoning_efforts:
            return False
        if req.data_classification not in caps.accepted_data_classifications:
            return False
        if req.maximum_latency_ms and model.typical_latency_ms > req.maximum_latency_ms:
            return False
        if req.maximum_cost_per_million_tokens is not None:
            highest_rate = max(
                model.input_cost_per_million_tokens,
                model.output_cost_per_million_tokens,
            )
            if highest_rate > req.maximum_cost_per_million_tokens:
                return False
        return True

    def select(self, requirements: ModelRequirements) -> ModelSelection:
        eligible = [
            model for model in self._registry.list_models()
            if self._eligible(model, requirements)
        ]
        if not eligible:
            raise NoEligibleModelError(
                "No available model satisfies all hard capability, privacy, latency, "
                "and cost constraints. The router will not silently relax requirements."
            )

        best_latency = min(model.typical_latency_ms for model in eligible)
        costs = [
            (model.input_cost_per_million_tokens + model.output_cost_per_million_tokens) / 2
            for model in eligible
        ]
        best_cost = min(costs)

        def score(model: ModelDescriptor) -> float:
            quality = model.quality_score
            latency = best_latency / model.typical_latency_ms
            average_cost = (
                model.input_cost_per_million_tokens + model.output_cost_per_million_tokens
            ) / 2
            cost = 1.0 if best_cost == 0 and average_cost == 0 else (
                best_cost / max(average_cost, 1e-12)
            )
            return 0.60 * quality + 0.20 * latency + 0.20 * cost

        chosen = max(
            eligible,
            key=lambda model: (score(model), model.quality_score, model.provider_id, model.model_id),
        )
        return ModelSelection(
            provider_id=chosen.provider_id,
            model_id=chosen.model_id,
            model_version=chosen.model_version,
            benchmark_id=chosen.benchmark_id,
            score=score(chosen),
            selection_reason=(
                "Passed all hard requirements; ranked by evaluation quality (60%), "
                "relative latency (20%), and estimated cost (20%)."
            ),
        )
