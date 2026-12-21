"""Provider-neutral contracts for model selection and invocation."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class DataClassification(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


class ModelMessage(BaseModel):
    model_config = ConfigDict(frozen=True)

    role: MessageRole
    content: str = Field(min_length=1)
    name: str | None = None


class ModelCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True)

    context_window_tokens: int = Field(gt=0)
    supports_structured_output: bool = False
    supports_tool_calling: bool = False
    supports_system_messages: bool = True
    reasoning_efforts: frozenset[str] = frozenset()
    accepted_data_classifications: frozenset[DataClassification] = frozenset(
        {DataClassification.PUBLIC}
    )


class ModelDescriptor(BaseModel):
    """Catalog metadata; quality and performance values come from evaluations."""

    model_config = ConfigDict(frozen=True)

    provider_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    capabilities: ModelCapabilities
    quality_score: float = Field(ge=0, le=1)
    benchmark_id: str = Field(min_length=1)
    input_cost_per_million_tokens: float = Field(ge=0)
    output_cost_per_million_tokens: float = Field(ge=0)
    typical_latency_ms: int = Field(gt=0)
    available: bool = True


class ModelRequirements(BaseModel):
    model_config = ConfigDict(frozen=True)

    minimum_context_tokens: int = Field(gt=0)
    structured_output: bool = False
    tool_calling: bool = False
    reasoning_effort: str | None = None
    data_classification: DataClassification = DataClassification.PUBLIC
    maximum_latency_ms: int | None = Field(default=None, gt=0)
    maximum_cost_per_million_tokens: float | None = Field(default=None, ge=0)


class ModelRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    messages: tuple[ModelMessage, ...] = Field(min_length=1)
    requirements: ModelRequirements
    max_output_tokens: int = Field(default=2048, gt=0)
    temperature: float = Field(default=0.0, ge=0, le=2)
    response_schema_name: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


class ModelToolCall(BaseModel):
    """A proposed tool call. It is data only; this package never executes it."""

    model_config = ConfigDict(frozen=True)

    call_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    arguments_json: str


class ModelUsage(BaseModel):
    model_config = ConfigDict(frozen=True)

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    estimated_cost: float | None = Field(default=None, ge=0)


class ModelResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    content: str = ""
    tool_calls: tuple[ModelToolCall, ...] = ()
    usage: ModelUsage = Field(default_factory=ModelUsage)
    provider_request_id: str | None = None
    finish_reason: str | None = None
    raw_metadata: dict[str, str] = Field(default_factory=dict)


class ModelSelection(BaseModel):
    model_config = ConfigDict(frozen=True)

    provider_id: str
    model_id: str
    model_version: str
    benchmark_id: str
    score: float
    selection_reason: str
    selected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ModelRunRecord(BaseModel):
    """Auditable invocation metadata; persistence is added in a later phase."""

    model_config = ConfigDict(frozen=True)

    request_id: str
    task_id: str
    selection: ModelSelection
    provider_request_id: str | None = None
    usage: ModelUsage
    attempt_count: int = Field(ge=1)
    duration_ms: int = Field(ge=0)
    succeeded: bool
    error_code: str | None = None


class ProviderErrorKind(StrEnum):
    TRANSIENT = "transient"
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    INVALID_REQUEST = "invalid_request"
    AUTHENTICATION = "authentication"
    PERMISSION = "permission"
    UNAVAILABLE = "unavailable"


class ProviderError(Exception):
    def __init__(
        self,
        message: str,
        kind: ProviderErrorKind,
        *,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.retry_after_seconds = retry_after_seconds


class NoEligibleModelError(Exception):
    """No catalog entry satisfies every hard request constraint."""


class ProviderNotRegisteredError(Exception):
    """A selected provider has no registered adapter."""


class ModelInvocationError(Exception):
    """Invocation failed after the configured retry budget was exhausted."""


def estimated_max_cost(descriptor: ModelDescriptor, output_tokens: int) -> float:
    """Conservative estimate assuming the full context window is consumed."""
    input_tokens = descriptor.capabilities.context_window_tokens
    return (
        input_tokens * descriptor.input_cost_per_million_tokens
        + output_tokens * descriptor.output_cost_per_million_tokens
    ) / 1_000_000
