"""Production composition root for the lease-aware autonomous pipeline.

Provider credentials and integrations are supplied by an operator-owned factory.
"""
from __future__ import annotations

import importlib
from collections.abc import Callable
from sqlalchemy.orm import sessionmaker

from engineering_guru.workflow.pipeline import AutonomousEngineeringPipeline, PipelineServices
from engineering_guru.workflow.worker import WorkerConfig, WorkerRuntime


class PipelineTaskHandler:
    """Adapt a worker task and its lease guard to the durable pipeline."""

    def __init__(self, pipeline: AutonomousEngineeringPipeline) -> None:
        self._pipeline = pipeline

    def __call__(self, task, lease_guard) -> None:
        self._pipeline.run(task, lease_guard)


def build_pipeline_worker(
    session_factory: sessionmaker,
    services: PipelineServices,
    config: WorkerConfig,
    *,
    max_correction_cycles: int = 2,
) -> WorkerRuntime:
    """Compose the durable pipeline with the lease-aware worker."""
    if not isinstance(services, PipelineServices):
        raise TypeError("services must be a PipelineServices instance")
    pipeline = AutonomousEngineeringPipeline(
        session_factory, services, max_correction_cycles=max_correction_cycles,
    )
    return WorkerRuntime(session_factory, PipelineTaskHandler(pipeline), config)


def load_pipeline_services(specification: str) -> PipelineServices:
    """Load a trusted operator-owned package.module:factory."""
    if not specification or ":" not in specification:
        raise ValueError("Pipeline services require package.module:factory syntax.")
    module_name, attribute = specification.split(":", 1)
    if not module_name or not attribute or "." in attribute:
        raise ValueError("Pipeline services factory must use package.module:factory syntax.")
    module = importlib.import_module(module_name)
    factory: Callable[[], object] | None = getattr(module, attribute, None)
    if not callable(factory):
        raise ValueError("Configured pipeline services factory is not callable.")
    services = factory()
    if not isinstance(services, PipelineServices):
        raise TypeError("Pipeline services factory must return PipelineServices.")
    return services
