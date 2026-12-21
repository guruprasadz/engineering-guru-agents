from datetime import timedelta
import threading
import time

import pytest

from engineering_guru.application.services import create_project, create_task, transition_task
from engineering_guru.domain.models import StateTransition, TaskState
from engineering_guru.persistence.database import (
    Base, create_database_engine, create_session_factory,
)
from engineering_guru.persistence.leases import LeaseLostError, acquire_lease, get_lease
from engineering_guru.workflow.worker import LeaseGuard, WorkerConfig, WorkerRuntime


@pytest.fixture
def database(tmp_path):
    engine = create_database_engine(f"sqlite:///{tmp_path / 'worker.db'}")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory() as session:
        project = create_project(session, "worker", "https://github.com/example/repo")
        task = create_task(session, project.id, "Run worker")
        task_id = task.id
        current = TaskState.RECEIVED
        version = 0
        for target in (
            TaskState.DISCOVERY, TaskState.SPECIFICATION,
            TaskState.PLANNING, TaskState.READY,
        ):
            task = transition_task(
                session,
                StateTransition(
                    task_id=task_id, from_state=current, to_state=target,
                    expected_version=version, reason="Prepare worker fixture",
                ),
            )
            current = target
            version += 1
    try:
        yield factory, task_id
    finally:
        engine.dispose()


def test_worker_claims_executes_and_releases_task(database):
    factory, task_id = database
    called = []

    def handler(task, guard):
        guard.assert_owned()
        called.append(task.id)

    runtime = WorkerRuntime(
        factory, handler,
        WorkerConfig(
            worker_id="worker-a", lease_ttl=timedelta(seconds=3),
            heartbeat_interval=timedelta(seconds=1), max_concurrency=1,
        ),
    )
    result = runtime.run_once()
    assert result.claimed == 1
    assert result.succeeded == 1
    assert called == [task_id]
    with factory() as session:
        lease = get_lease(session, task_id)
    assert lease is not None and lease.owner == ""


def test_worker_records_failure_and_releases_lease(database):
    factory, task_id = database

    def handler(task, guard):
        raise RuntimeError("simulated failure")

    runtime = WorkerRuntime(
        factory, handler,
        WorkerConfig(
            worker_id="worker-a", lease_ttl=timedelta(seconds=3),
            heartbeat_interval=timedelta(seconds=1), max_concurrency=1,
        ),
    )
    result = runtime.run_once()
    assert result.failed == 1
    with factory() as session:
        lease = get_lease(session, task_id)
        from engineering_guru.persistence.journal import list_events
        assert any(event.event_type == "worker_failed" for event in list_events(session, task_id))
    assert lease is not None and lease.owner == ""


def test_two_workers_do_not_process_same_live_task(database):
    factory, task_id = database
    calls = []

    def handler(task, guard):
        calls.append(task.id)
        time.sleep(0.15)
        guard.assert_owned()

    config_a = WorkerConfig(
        worker_id="worker-a", lease_ttl=timedelta(seconds=3),
        heartbeat_interval=timedelta(seconds=1), max_concurrency=1,
    )
    config_b = WorkerConfig(
        worker_id="worker-b", lease_ttl=timedelta(seconds=3),
        heartbeat_interval=timedelta(seconds=1), max_concurrency=1,
    )
    a = WorkerRuntime(factory, handler, config_a)
    b = WorkerRuntime(factory, handler, config_b)
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(a.run_once())),
        threading.Thread(target=lambda: results.append(b.run_once())),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert calls.count(task_id) == 1
    assert sum(result.claimed for result in results) == 1


def test_guard_rejects_expired_lease(database):
    factory, task_id = database
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    with factory() as session:
        lease = acquire_lease(
            session, task_id, "worker-a", ttl=timedelta(milliseconds=1), now=now,
        )
    time.sleep(0.01)
    guard = LeaseGuard(factory, lease, ttl=timedelta(seconds=1))
    with pytest.raises(LeaseLostError):
        guard.assert_owned()


def test_worker_config_rejects_unsafe_heartbeat_interval():
    with pytest.raises(ValueError, match="shorter"):
        WorkerConfig(
            worker_id="worker-a", lease_ttl=timedelta(seconds=10),
            heartbeat_interval=timedelta(seconds=10),
        )



def test_worker_failure_uses_retry_backoff(database):
    factory, _ = database

    def handler(task, guard):
        raise RuntimeError("transient failure")

    runtime = WorkerRuntime(
        factory, handler,
        WorkerConfig(
            worker_id="worker-retry", lease_ttl=timedelta(seconds=3),
            heartbeat_interval=timedelta(seconds=1), max_concurrency=1,
            retry_backoff_seconds=60,
        ),
    )
    first = runtime.run_once()
    second = runtime.run_once()
    assert first.failed == 1
    assert second.claimed == 0



def test_worker_renews_lease_during_long_handler(database):
    factory, task_id = database
    observed = []

    def handler(task, guard):
        time.sleep(0.18)
        guard.assert_owned()
        observed.append(task.id)

    runtime = WorkerRuntime(
        factory, handler,
        WorkerConfig(
            worker_id="worker-heartbeat",
            lease_ttl=timedelta(milliseconds=100),
            heartbeat_interval=timedelta(milliseconds=25),
            max_concurrency=1,
        ),
    )
    result = runtime.run_once()
    assert result.succeeded == 1
    assert observed == [task_id]
