"""Provider adapter protocol. Implementations must not execute returned tool calls."""

from typing import Protocol

from engineering_guru.models.contracts import ModelRequest, ModelResponse


class ModelProvider(Protocol):
    @property
    def provider_id(self) -> str: ...

    def generate(
        self,
        request: ModelRequest,
        *,
        model_id: str,
        timeout_seconds: float,
    ) -> ModelResponse:
        """Perform one bounded provider request and return a normalized response."""
