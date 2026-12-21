"""Bounded model invocation and structured-response validation."""

from __future__ import annotations

from time import monotonic
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from engineering_guru.models.contracts import (
    ModelInvocationError,
    ModelRequest,
    ModelResponse,
    ModelRunRecord,
    ModelSelection,
    ModelUsage,
    ProviderError,
    ProviderErrorKind,
    ProviderNotRegisteredError,
)
from engineering_guru.models.registry import ModelProviderRegistry
from engineering_guru.models.router import ModelRouter

T = TypeVar("T", bound=BaseModel)
_RETRYABLE = {ProviderErrorKind.TRANSIENT, ProviderErrorKind.RATE_LIMITED, ProviderErrorKind.TIMEOUT}


class ModelGateway:
    def __init__(
        self,
        registry: ModelProviderRegistry,
        router: ModelRouter,
        *,
        timeout_seconds: float = 60.0,
        max_attempts: int = 2,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_attempts < 1 or max_attempts > 5:
            raise ValueError("max_attempts must be between 1 and 5")
        self._registry = registry
        self._router = router
        self._timeout_seconds = timeout_seconds
        self._max_attempts = max_attempts

    def invoke(self, request: ModelRequest) -> tuple[ModelResponse, ModelRunRecord]:
        selection = self._router.select(request.requirements)
        provider = self._registry.get_provider(selection.provider_id)
        if provider is None:
            raise ProviderNotRegisteredError(
                f"No adapter registered for provider {selection.provider_id!r}."
            )

        started = monotonic()
        last_error: ProviderError | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = provider.generate(
                    request,
                    model_id=selection.model_id,
                    timeout_seconds=self._timeout_seconds,
                )
                duration_ms = int((monotonic() - started) * 1000)
                record = ModelRunRecord(
                    request_id=request.request_id,
                    task_id=request.task_id,
                    selection=selection,
                    provider_request_id=response.provider_request_id,
                    usage=response.usage,
                    attempt_count=attempt,
                    duration_ms=duration_ms,
                    succeeded=True,
                )
                return response, record
            except ProviderError as error:
                last_error = error
                if error.kind not in _RETRYABLE or attempt == self._max_attempts:
                    break

        assert last_error is not None
        duration_ms = int((monotonic() - started) * 1000)
        raise ModelInvocationError(
            f"Provider invocation failed after {attempt} attempt(s); "
            f"category={last_error.kind.value}, duration_ms={duration_ms}."
        ) from last_error

    @staticmethod
    def validate_structured_response(response: ModelResponse, schema: type[T]) -> T:
        """Validate JSON content against a caller-supplied Pydantic schema."""
        try:
            return schema.model_validate_json(response.content)
        except (ValidationError, ValueError) as error:
            raise ValueError(
                f"Model response did not satisfy {schema.__name__}: {error}"
            ) from error
