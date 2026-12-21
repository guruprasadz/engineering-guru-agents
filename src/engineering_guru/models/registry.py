"""In-memory model catalog and provider adapter registry."""

from engineering_guru.models.contracts import ModelDescriptor
from engineering_guru.models.provider import ModelProvider


class ModelProviderRegistry:
    def __init__(self) -> None:
        self._catalog: dict[tuple[str, str], ModelDescriptor] = {}
        self._providers: dict[str, ModelProvider] = {}

    def register_model(self, descriptor: ModelDescriptor) -> None:
        key = (descriptor.provider_id, descriptor.model_id)
        self._catalog[key] = descriptor

    def register_provider(self, provider: ModelProvider) -> None:
        self._providers[provider.provider_id] = provider

    def list_models(self) -> tuple[ModelDescriptor, ...]:
        return tuple(self._catalog.values())

    def get_model(self, provider_id: str, model_id: str) -> ModelDescriptor:
        return self._catalog[(provider_id, model_id)]

    def get_provider(self, provider_id: str) -> ModelProvider | None:
        return self._providers.get(provider_id)
