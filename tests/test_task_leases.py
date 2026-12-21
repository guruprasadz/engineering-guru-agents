"""Concurrency and ownership-fencing tests for durable task leases."""

from datetime import datetime, timedelta, timezone

import pytest

from engineering_guru.application.services import create_project, create_task
from engineering_guru.domain.errors import NotFoundError
from engineering_guru.persistence.database import Base, create_database_engine, create_session_factory
from engineering_guru.persistence.leases import (
    LeaseHeldError,
    LeaseLostError,
    acquire_lease,
    get_lease,
    heartbeat_lease,
    release_lease,
)


@pytest.fixture
def database():
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    with factory() as session:
        project = create_project(session, "leases", "https://github.com/example/repo")
        task = create_task(session, project.id, "Exercise lease ownership")
        task_id = task.id
    try:
        yield factory, task_id
    finally:
        engine.dispose()


def test_acquire_and_heartbeat_preserve_fencing_token(database):
    factory, task_id = database
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with factory() as session:
        first = acquire_lease(session, task_id, "worker-a", ttl=timedelta(seconds=30), now=now)
        same_owner = acquire_lease(
            session, task_id, "worker-a", ttl=timedelta(seconds=30),
            now=now + timedelta(seconds=5),
        )
        assert first.fencing_token == same_owner.fencing_token
        renewed = heartbeat_lease(
            session, task_id, "worker-a", first.fencing_token,
            ttl=timedelta(seconds=45), now=now + timedelta(seconds=10),
        )
        assert renewed.expires_at == now + timedelta(seconds=55)


def test_live_lease_rejects_different_worker(database):
    factory, task_id = database
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with factory() as session:
        acquire_lease(session, task_id, "worker-a", now=now)
        with pytest.raises(LeaseHeldError):
            acquire_lease(session, task_id, "worker-b", now=now + timedelta(seconds=1))


def test_expired_lease_reacquisition_increments_fencing_token(database):
    factory, task_id = database
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with factory() as session:
        original = acquire_lease(
            session, task_id, "worker-a", ttl=timedelta(seconds=5), now=now,
        )
        successor = acquire_lease(
            session, task_id, "worker-b", ttl=timedelta(seconds=5),
            now=now + timedelta(seconds=6),
        )
        assert successor.fencing_token == original.fencing_token + 1
        assert successor.owner == "worker-b"
        with pytest.raises(LeaseLostError):
            heartbeat_lease(session, task_id, "worker-a", original.fencing_token, now=now + timedelta(seconds=7))


def test_stale_owner_cannot_release_successor_lease(database):
    factory, task_id = database
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with factory() as session:
        original = acquire_lease(session, task_id, "worker-a", ttl=timedelta(seconds=5), now=now)
        successor = acquire_lease(
            session, task_id, "worker-b", ttl=timedelta(seconds=5),
            now=now + timedelta(seconds=6),
        )
        with pytest.raises(LeaseLostError):
            release_lease(session, task_id, "worker-a", original.fencing_token)
        assert get_lease(session, task_id).fencing_token == successor.fencing_token


def test_unknown_task_cannot_be_leased(database):
    factory, _ = database
    with factory() as session:
        with pytest.raises(NotFoundError):
            acquire_lease(session, "missing", "worker-a")



def test_release_retains_fencing_token_for_next_owner(database):
    factory, task_id = database
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with factory() as session:
        first = acquire_lease(session, task_id, "worker-a", now=now)
        release_lease(
            session, task_id, "worker-a", first.fencing_token,
            now=now + timedelta(seconds=1),
        )
        released = get_lease(session, task_id)
        assert released.owner == ""
        successor = acquire_lease(
            session, task_id, "worker-b", now=now + timedelta(seconds=2),
        )
        assert successor.fencing_token == first.fencing_token + 1


def test_expired_owner_cannot_release_without_successor(database):
    factory, task_id = database
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with factory() as session:
        lease = acquire_lease(
            session, task_id, "worker-a", ttl=timedelta(seconds=1), now=now,
        )
        with pytest.raises(LeaseLostError):
            release_lease(
                session, task_id, "worker-a", lease.fencing_token,
                now=now + timedelta(seconds=2),
            )
