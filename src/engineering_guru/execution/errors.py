"""Execution-provider errors exposed to application services."""


class ExecutionProviderError(RuntimeError):
    """The provider could not complete or reconcile an execution operation."""


class ExecutionTimeoutError(ExecutionProviderError):
    """A command exceeded its deadline and its environment was stopped."""
