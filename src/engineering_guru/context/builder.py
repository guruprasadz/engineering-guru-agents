"""Build bounded, reproducible model context from structured task evidence."""

from __future__ import annotations

from enum import IntEnum

from pydantic import BaseModel, ConfigDict, Field


class ContextPriority(IntEnum):
    CRITICAL = 0
    HIGH = 1
    NORMAL = 2
    LOW = 3


class ContextBudget(BaseModel):
    model_config = ConfigDict(frozen=True)

    total_tokens: int = Field(gt=0)
    output_reserve_tokens: int = Field(default=4096, ge=0)
    safety_margin_tokens: int = Field(default=1024, ge=0)

    @property
    def input_tokens(self) -> int:
        available = self.total_tokens - self.output_reserve_tokens - self.safety_margin_tokens
        if available <= 0:
            raise ValueError("Context budget leaves no room for input messages.")
        return available


class ContextItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str = Field(min_length=1, max_length=120)
    content: str
    priority: ContextPriority = ContextPriority.NORMAL
    source_ref: str | None = None
    required: bool = False


class IncludedContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    content: str
    estimated_tokens: int
    source_ref: str | None = None
    truncated: bool = False


class ContextBundle(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[IncludedContext, ...]
    estimated_input_tokens: int
    omitted_keys: tuple[str, ...]
    truncated_keys: tuple[str, ...]
    budget_tokens: int


def estimate_tokens(text: str) -> int:
    """Conservative, provider-neutral approximation; not a tokenizer substitute."""
    if not text:
        return 0
    return max(1, (len(text.encode("utf-8")) + 2) // 3)


def _truncate_to_tokens(content: str, budget: int) -> str:
    if budget <= 0:
        return ""
    # UTF-8 byte slicing is avoided so multi-byte characters remain intact.
    low, high = 0, len(content)
    while low < high:
        middle = (low + high + 1) // 2
        if estimate_tokens(content[:middle]) <= budget:
            low = middle
        else:
            high = middle - 1
    return content[:low]


def build_context(items: tuple[ContextItem, ...] | list[ContextItem], budget: ContextBudget) -> ContextBundle:
    """Prioritize task evidence and produce stable output independent of input order."""
    ordered = sorted(items, key=lambda item: (item.priority, item.key))
    if len({item.key for item in ordered}) != len(ordered):
        raise ValueError("Context item keys must be unique.")

    remaining = budget.input_tokens
    included: list[IncludedContext] = []
    omitted: list[str] = []
    truncated: list[str] = []

    for item in ordered:
        needed = estimate_tokens(item.content)
        if needed <= remaining:
            included.append(IncludedContext(
                key=item.key, content=item.content, estimated_tokens=needed,
                source_ref=item.source_ref,
            ))
            remaining -= needed
            continue
        if item.required:
            raise ValueError(f"Required context item '{item.key}' does not fit the input budget.")
        if remaining > 0 and item.priority <= ContextPriority.HIGH:
            partial = _truncate_to_tokens(item.content, remaining)
            used = estimate_tokens(partial)
            if partial:
                included.append(IncludedContext(
                    key=item.key, content=partial, estimated_tokens=used,
                    source_ref=item.source_ref, truncated=True,
                ))
                remaining -= used
                truncated.append(item.key)
                continue
        omitted.append(item.key)

    used_tokens = budget.input_tokens - remaining
    return ContextBundle(
        items=tuple(included), estimated_input_tokens=used_tokens,
        omitted_keys=tuple(omitted), truncated_keys=tuple(truncated),
        budget_tokens=budget.input_tokens,
    )
