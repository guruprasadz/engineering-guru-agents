"""Structured logs, correlation context, redaction, and bounded-cardinality metrics."""

from __future__ import annotations

import json
import logging
import re
import sys
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Iterator


_task_id: ContextVar[str | None] = ContextVar("ega_task_id", default=None)
_correlation_id: ContextVar[str | None] = ContextVar("ega_correlation_id", default=None)

_PATTERNS = (
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key)\s*([=:])\s*([^\s,;]+)"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
)


def redact_secrets(value: str) -> str:
    """Redact common credentials before data reaches a log sink."""
    result = value
    for pattern in _PATTERNS:
        if pattern.pattern.startswith("(?i)(password"):
            result = pattern.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", result)
        elif pattern.pattern.startswith("-----BEGIN"):
            result = pattern.sub("[REDACTED PRIVATE KEY]", result)
        elif "authorization" in pattern.pattern.lower():
            result = pattern.sub(r"\1[REDACTED]", result)
        elif "bearer" in pattern.pattern.lower():
            result = pattern.sub(r"\1[REDACTED]", result)
        else:
            result = pattern.sub("[REDACTED]", result)
    return result


@contextmanager
def bind_observability_context(
    *, task_id: str | None = None, correlation_id: str | None = None
) -> Iterator[None]:
    """Bind non-secret identifiers to logs emitted in the current execution context."""
    task_token = _task_id.set(task_id) if task_id is not None else None
    correlation_token = (
        _correlation_id.set(correlation_id) if correlation_id is not None else None
    )
    try:
        yield
    finally:
        if task_token is not None:
            _task_id.reset(task_token)
        if correlation_token is not None:
            _correlation_id.reset(correlation_token)


class JsonLogFormatter(logging.Formatter):
    """Emit a stable JSON envelope and redact message/exception text."""

    _ALLOWED_EXTRA = {
        "event", "component", "operation", "outcome", "duration_ms",
        "provider", "model", "attempt", "state",
    }

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
            "task_id": _task_id.get(),
            "correlation_id": _correlation_id.get(),
        }
        for key in self._ALLOWED_EXTRA:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = redact_secrets(str(value)) if isinstance(value, str) else value
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def configure_logging(level: int = logging.INFO, *, stream=None) -> None:
    """Configure one root JSON handler without duplicating handlers on re-entry."""
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonLogFormatter())
    root.addHandler(handler)
    root.setLevel(level)


class MetricsRegistry:
    """Thread-safe in-process metrics with a strict low-cardinality label schema."""

    _ALLOWED_LABELS = {"component", "operation", "outcome"}

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._observations: dict[
            tuple[str, tuple[tuple[str, str], ...]], tuple[int, float, float]
        ] = {}

    @classmethod
    def _key(cls, name: str, labels: dict[str, str] | None):
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name):
            raise ValueError("Metric names must be lowercase snake_case.")
        normalized = labels or {}
        if set(normalized) - cls._ALLOWED_LABELS:
            raise ValueError("Metric labels are restricted to component, operation, and outcome.")
        if any(not value or len(value) > 64 for value in normalized.values()):
            raise ValueError("Metric label values must contain 1 to 64 characters.")
        return name, tuple(sorted(normalized.items()))

    def increment(self, name: str, value: float = 1.0, *, labels: dict[str, str] | None = None) -> None:
        if value < 0:
            raise ValueError("Counter increments cannot be negative.")
        key = self._key(name, labels)
        with self._lock:
            self._counters[key] = self._counters.get(key, 0.0) + value

    def observe(self, name: str, value: float, *, labels: dict[str, str] | None = None) -> None:
        if value < 0:
            raise ValueError("Metric observations cannot be negative.")
        key = self._key(name, labels)
        with self._lock:
            count, total, maximum = self._observations.get(key, (0, 0.0, 0.0))
            self._observations[key] = (count + 1, total + value, max(maximum, value))

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "counters": [
                    {"name": name, "labels": dict(labels), "value": value}
                    for (name, labels), value in sorted(self._counters.items())
                ],
                "observations": [
                    {
                        "name": name, "labels": dict(labels), "count": count,
                        "sum": total, "max": maximum,
                    }
                    for (name, labels), (count, total, maximum)
                    in sorted(self._observations.items())
                ],
            }
