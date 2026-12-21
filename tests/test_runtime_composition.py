import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from engineering_guru.workflow.pipeline import PipelineServices
from engineering_guru.workflow.runtime import (
    PipelineTaskHandler, build_pipeline_worker, load_pipeline_services,
)
from engineering_guru.workflow.worker import WorkerConfig


@pytest.fixture
def session_factory():
    from engineering_guru.persistence import models  # noqa: F401
    from engineering_guru.persistence.database import Base
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    yield factory
    engine.dispose()


class FakePipeline:
    def __init__(self):
        self.calls = []

    def run(self, task, guard):
        self.calls.append((task, guard))


def make_services():
    noop = lambda *_: {}
    return PipelineServices(noop, noop, noop, noop, lambda *_: False)


def test_pipeline_task_handler_delegates_task_and_lease():
    pipeline = FakePipeline()
    handler = PipelineTaskHandler(pipeline)
    task, guard = object(), object()
    handler(task, guard)
    assert pipeline.calls == [(task, guard)]


def test_build_pipeline_worker_composes_worker_and_pipeline(session_factory):
    worker = build_pipeline_worker(
        session_factory, make_services(), WorkerConfig(worker_id="phase19-test")
    )
    assert isinstance(worker.handler, PipelineTaskHandler)


def test_build_pipeline_worker_rejects_wrong_service_type(session_factory):
    with pytest.raises(TypeError, match="PipelineServices"):
        build_pipeline_worker(session_factory, object(), WorkerConfig(worker_id="bad"))


def test_load_pipeline_services_invokes_factory(monkeypatch):
    import engineering_guru.workflow.runtime as runtime
    from types import ModuleType

    module = ModuleType("phase19_factory")
    module.build = make_services
    monkeypatch.setattr(runtime.importlib, "import_module", lambda _name: module)
    assert isinstance(load_pipeline_services("phase19_factory:build"), PipelineServices)


@pytest.mark.parametrize("spec", ["", "bad", ":build", "phase19_factory:"])
def test_load_pipeline_services_rejects_invalid_spec(spec):
    with pytest.raises(ValueError):
        load_pipeline_services(spec)
