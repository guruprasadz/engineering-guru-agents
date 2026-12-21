"""Structured logging, secret redaction, metrics, and health diagnostics tests."""

import io
import json
import logging

import pytest

from engineering_guru.observability.telemetry import (
    JsonLogFormatter,
    MetricsRegistry,
    bind_observability_context,
    redact_secrets,
)


def test_redacts_common_secret_formats():
    message = (
        "Authorization: Bearer abc.def.ghi token=super-secret "
        "ghp_123456789012345678901234567890 AKIAABCDEFGHIJKLMNOP"
    )
    redacted = redact_secrets(message)
    assert "abc.def.ghi" not in redacted
    assert "super-secret" not in redacted
    assert "ghp_123456789012345678901234567890" not in redacted
    assert "AKIAABCDEFGHIJKLMNOP" not in redacted


def test_redacts_private_key_blocks():
    redacted = redact_secrets(
        "key=-----BEGIN PRIVATE KEY-----\nprivate-material\n-----END PRIVATE KEY-----"
    )
    assert "private-material" not in redacted


def test_json_log_contains_context_and_redacted_message():
    record = logging.LogRecord(
        "ega.test", logging.INFO, __file__, 10,
        "Calling provider with token=top-secret", (), None,
    )
    with bind_observability_context(task_id="task-1", correlation_id="corr-1"):
        rendered = JsonLogFormatter().format(record)
    payload = json.loads(rendered)
    assert payload["task_id"] == "task-1"
    assert payload["correlation_id"] == "corr-1"
    assert "top-secret" not in rendered
    assert payload["level"] == "INFO"


def test_context_is_reset_after_scope():
    record = logging.LogRecord("ega.test", logging.INFO, __file__, 10, "hello", (), None)
    with bind_observability_context(task_id="task-1"):
        inside = json.loads(JsonLogFormatter().format(record))
    outside = json.loads(JsonLogFormatter().format(record))
    assert inside["task_id"] == "task-1"
    assert outside["task_id"] is None


def test_metrics_support_bounded_labels_and_aggregate_observations():
    metrics = MetricsRegistry()
    metrics.increment("workflow_transitions_total", labels={"component": "workflow", "outcome": "success"})
    metrics.observe("command_duration_seconds", 1.5, labels={"component": "execution"})
    metrics.observe("command_duration_seconds", 2.5, labels={"component": "execution"})
    snapshot = metrics.snapshot()
    assert snapshot["counters"][0]["value"] == 1
    observation = snapshot["observations"][0]
    assert observation["count"] == 2
    assert observation["sum"] == 4.0
    assert observation["max"] == 2.5


def test_metrics_reject_high_cardinality_or_secret_labels():
    metrics = MetricsRegistry()
    with pytest.raises(ValueError, match="restricted"):
        metrics.increment("requests_total", labels={"user_id": "123"})
    with pytest.raises(ValueError, match="snake_case"):
        metrics.increment("RequestCount")


def test_configure_logging_replaces_handlers_without_duplication():
    from engineering_guru.observability.telemetry import configure_logging

    stream = io.StringIO()
    configure_logging(stream=stream)
    configure_logging(stream=stream)
    logger = logging.getLogger("ega.test")
    logger.info("hello")
    lines = stream.getvalue().strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["message"] == "hello"
