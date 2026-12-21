import pytest

from engineering_guru.context.builder import (
    ContextBudget, ContextItem, ContextPriority, build_context,
)


def test_context_order_is_deterministic():
    items = [
        ContextItem(key="repo", content="repository facts", priority=ContextPriority.NORMAL),
        ContextItem(key="task", content="task objective", priority=ContextPriority.CRITICAL),
    ]
    budget = ContextBudget(total_tokens=1000, output_reserve_tokens=100, safety_margin_tokens=50)
    first = build_context(items, budget)
    second = build_context(list(reversed(items)), budget)
    assert first == second
    assert [item.key for item in first.items] == ["task", "repo"]


def test_required_context_must_fit():
    items = [ContextItem(key="required", content="x" * 1000, required=True)]
    budget = ContextBudget(total_tokens=100, output_reserve_tokens=10, safety_margin_tokens=10)
    with pytest.raises(ValueError, match="does not fit"):
        build_context(items, budget)


def test_low_priority_context_is_omitted_when_budget_is_exhausted():
    items = [
        ContextItem(key="critical", content="x" * 180, priority=ContextPriority.CRITICAL),
        ContextItem(key="optional", content="y" * 100, priority=ContextPriority.LOW),
    ]
    budget = ContextBudget(total_tokens=100, output_reserve_tokens=20, safety_margin_tokens=10)
    result = build_context(items, budget)
    assert "optional" in result.omitted_keys
