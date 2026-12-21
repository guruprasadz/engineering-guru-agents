from engineering_guru.application.services import create_project, create_task, get_task, transition_task
from engineering_guru.domain.models import StateTransition, TaskState
from engineering_guru.persistence.database import Base, create_database_engine, create_session_factory
from engineering_guru.workflow.pipeline import AutonomousEngineeringPipeline, PipelineServices
import pytest


class Guard:
    def assert_owned(self):
        pass


def ready_task(factory):
    with factory() as session:
        project = create_project(session, "pipeline", "https://github.com/example/repo")
        task = create_task(session, project.id, "Implement a feature")
        state, version = TaskState.RECEIVED, 0
        for target in (TaskState.DISCOVERY, TaskState.SPECIFICATION, TaskState.PLANNING, TaskState.READY):
            task = transition_task(session, StateTransition(
                task_id=task.id, from_state=state, to_state=target,
                expected_version=version, reason="Prepare pipeline test",
            ))
            state, version = target, version + 1
        return task


@pytest.fixture
def database(tmp_path):
    engine = create_database_engine(f"sqlite:///{tmp_path / 'pipeline.db'}")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    try:
        yield factory
    finally:
        engine.dispose()


def make_services(calls, *, verification=None, review=None, authorized=False):
    def stage(name, result):
        def invoke(task, guard, context):
            guard.assert_owned()
            calls.append((name, context.idempotency_key))
            return result
        return invoke
    return PipelineServices(
        implement=stage("implement", {"files_changed": 2}),
        verify=stage("verify", verification or {"passed": True}),
        review=stage("review", review or {"approved": True}),
        deliver=stage("deliver", {"pull_request": 123}),
        delivery_authorized=lambda task, guard: authorized['allowed'] if isinstance(authorized, dict) else authorized,
    )


def test_pipeline_requires_separate_delivery_approval(database):
    task, calls = ready_task(database), []
    authorization = {"allowed": False}
    pipeline = AutonomousEngineeringPipeline(
        database, make_services(calls, authorized=authorization),
    )
    first = pipeline.run(task, Guard())
    assert first.state == TaskState.REVIEWING
    assert first.blocked_reason == "awaiting_delivery_approval"
    authorization["allowed"] = True
    with database() as session:
        persisted = get_task(session, task.id)
    completed = pipeline.run(persisted, Guard())
    assert completed.state == TaskState.COMPLETED
    assert [name for name, _ in calls] == ["implement", "verify", "review", "deliver"]


def test_pipeline_recovers_without_repeating_completed_stages(database):
    task, calls = ready_task(database), []
    pipeline = AutonomousEngineeringPipeline(database, make_services(calls))
    first = pipeline.run(task, Guard())
    assert first.blocked_reason == "awaiting_delivery_approval"
    with database() as session:
        persisted = get_task(session, task.id)
    second = pipeline.run(persisted, Guard())
    assert second.state == TaskState.REVIEWING
    assert [name for name, _ in calls] == ["implement", "verify", "review"]


def test_pipeline_allows_one_bounded_verification_correction(database):
    task, calls = ready_task(database), []
    results = iter(({"passed": False}, {"passed": True}))
    base = make_services(calls)
    def verify(task, guard, context):
        calls.append(("verify", context.idempotency_key))
        return next(results)
    services = PipelineServices(
        implement=base.implement, verify=verify, review=base.review,
        deliver=base.deliver, delivery_authorized=lambda task, guard: False,
    )
    pipeline = AutonomousEngineeringPipeline(database, services, max_correction_cycles=1)
    first = pipeline.run(task, Guard())
    assert first.state == TaskState.IMPLEMENTING
    with database() as session:
        persisted = get_task(session, task.id)
    second = pipeline.run(persisted, Guard())
    assert second.state == TaskState.REVIEWING
    assert second.blocked_reason == "awaiting_delivery_approval"
    assert [name for name, _ in calls].count("implement") == 2
    assert [name for name, _ in calls].count("verify") == 2


def test_pipeline_stops_when_independent_review_rejects(database):
    task, calls = ready_task(database), []
    pipeline = AutonomousEngineeringPipeline(
        database, make_services(calls, review={"approved": False}),
    )
    outcome = pipeline.run(task, Guard())
    assert outcome.state == TaskState.BLOCKED
    assert outcome.blocked_reason == "review_not_approved"
    assert "deliver" not in [name for name, _ in calls]


def test_pipeline_rejects_non_json_stage_result(database):
    task = ready_task(database)
    base = make_services([])
    services = PipelineServices(
        implement=lambda task, guard, context: {"invalid": object()},
        verify=base.verify, review=base.review, deliver=base.deliver,
        delivery_authorized=base.delivery_authorized,
    )
    with pytest.raises(ValueError, match="JSON serializable"):
        AutonomousEngineeringPipeline(database, services).run(task, Guard())
