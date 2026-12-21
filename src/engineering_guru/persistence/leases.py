"""Durable task leases with ownership fencing for concurrent workers.

A lease is an ownership record. A new lease starts at fencing token one; expiry
and takeover increment the token. Workers must present both the owner and fencing
token when renewing or releasing a lease, so delayed work from a previous owner
cannot mutate lease state after another worker takes ownership.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from engineering_guru.domain.errors import ConflictError, NotFoundError
from engineering_guru.persistence.models import TaskRecord, utc_now


class LeaseError(ConflictError):
    """Base class for task lease ownership conflicts."""


class LeaseHeldError(LeaseError):
    """Raised when another worker owns a live lease."""


class LeaseLostError(LeaseError):
    """Raised when a worker's ownership token is stale or no longer valid."""


@dataclass(frozen=True)
class TaskLease:
    task_id: str
    owner: str
    fencing_token: int
    acquired_at: datetime
    expires_at: datetime


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _lease_from_record(record) -> TaskLease:
    return TaskLease(
        task_id=record.task_id,
        owner=record.owner,
        fencing_token=record.fencing_token,
        acquired_at=_as_utc(record.acquired_at),
        expires_at=_as_utc(record.expires_at),
    )


def acquire_lease(
    session: Session,
    task_id: str,
    owner: str,
    *,
    ttl: timedelta = timedelta(seconds=60),
    now: datetime | None = None,
) -> TaskLease:
    """Acquire an unowned/expired lease, or renew the same live owner.

    Re-acquiring by the current owner before expiry is idempotent and preserves
    the fencing token. Re-acquiring after expiry rotates the token, even when
    the owner string is unchanged, invalidating delayed work from the prior run.
    """
    clean_owner = owner.strip()
    if not clean_owner or len(clean_owner) > 120:
        raise ValueError("owner must contain 1 to 120 characters")
    if ttl.total_seconds() <= 0:
        raise ValueError("ttl must be positive")

    current_time = _as_utc(now or utc_now())
    expires_at = current_time + ttl
    from engineering_guru.persistence.models import TaskLeaseRecord as LeaseRow

    task = session.get(TaskRecord, task_id)
    if task is None:
        raise NotFoundError(f"Task {task_id} was not found.")

    existing = session.scalar(
        select(LeaseRow).where(LeaseRow.task_id == task_id).with_for_update()
    )
    if existing is None:
        row = LeaseRow(
            id=str(uuid4()), task_id=task_id, owner=clean_owner,
            fencing_token=1, acquired_at=current_time, heartbeat_at=current_time,
            expires_at=expires_at,
        )
        session.add(row)
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise LeaseHeldError("Task lease was acquired concurrently; retry acquisition.") from exc
        session.commit()
        return _lease_from_record(row)

    existing_expiry = _as_utc(existing.expires_at)
    if existing.owner == clean_owner and existing_expiry > current_time:
        existing.heartbeat_at = current_time
        existing.expires_at = expires_at
        session.commit()
        return _lease_from_record(existing)

    if existing_expiry > current_time:
        session.rollback()
        raise LeaseHeldError(
            f"Task {task_id} is leased by another worker until {existing_expiry.isoformat()}."
        )

    previous_token = existing.fencing_token
    result = session.execute(
        update(LeaseRow)
        .where(
            LeaseRow.task_id == task_id,
            LeaseRow.fencing_token == previous_token,
            LeaseRow.expires_at <= current_time,
        )
        .values(
            owner=clean_owner,
            fencing_token=previous_token + 1,
            acquired_at=current_time,
            heartbeat_at=current_time,
            expires_at=expires_at,
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise LeaseHeldError("Task lease changed concurrently; retry acquisition.")
    session.commit()
    session.expire_all()
    refreshed = session.scalar(select(LeaseRow).where(LeaseRow.task_id == task_id))
    return _lease_from_record(refreshed)


def heartbeat_lease(
    session: Session,
    task_id: str,
    owner: str,
    fencing_token: int,
    *,
    ttl: timedelta = timedelta(seconds=60),
    now: datetime | None = None,
) -> TaskLease:
    """Extend a lease only when owner, fencing token, and expiry all match."""
    if ttl.total_seconds() <= 0:
        raise ValueError("ttl must be positive")
    current_time = _as_utc(now or utc_now())
    from engineering_guru.persistence.models import TaskLeaseRecord as LeaseRow

    result = session.execute(
        update(LeaseRow)
        .where(
            LeaseRow.task_id == task_id,
            LeaseRow.owner == owner,
            LeaseRow.fencing_token == fencing_token,
            LeaseRow.expires_at > current_time,
        )
        .values(heartbeat_at=current_time, expires_at=current_time + ttl)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise LeaseLostError("Cannot heartbeat: task lease is expired or ownership token is stale.")
    session.commit()
    session.expire_all()
    row = session.scalar(select(LeaseRow).where(LeaseRow.task_id == task_id))
    return _lease_from_record(row)


def release_lease(
    session: Session,
    task_id: str,
    owner: str,
    fencing_token: int,
    *,
    now: datetime | None = None,
    commit: bool = True,
) -> None:
    """Relinquish a live lease while preserving its token for the next owner.

    Set commit=False when composing release with another durable operation in
    the caller's transaction.
    """
    current_time = _as_utc(now or utc_now())
    from engineering_guru.persistence.models import TaskLeaseRecord as LeaseRow

    result = session.execute(
        update(LeaseRow)
        .where(
            LeaseRow.task_id == task_id,
            LeaseRow.owner == owner,
            LeaseRow.fencing_token == fencing_token,
            LeaseRow.expires_at > current_time,
        )
        .values(owner="", expires_at=current_time)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise LeaseLostError("Cannot release: task lease is expired or ownership token is stale.")
    if commit:
        session.commit()
        session.expire_all()


def get_lease(session: Session, task_id: str) -> TaskLease | None:
    """Return the current lease record, including an expired one for diagnostics."""
    from engineering_guru.persistence.models import TaskLeaseRecord as LeaseRow

    row = session.scalar(select(LeaseRow).where(LeaseRow.task_id == task_id))
    return _lease_from_record(row) if row is not None else None
