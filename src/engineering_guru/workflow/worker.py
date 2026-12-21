"""Lease-aware polling worker runtime with bounded concurrency and recovery.

Workers own no durable task state. They claim eligible tasks through the lease
table, renew ownership on a separate database session, and invoke an injected
handler. The handler receives a LeaseGuard and must use it before every
side-effecting operation.
"""

from __future__ import annotations

import logging
import socket
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol
from uuid import uuid4

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import sessionmaker

from engineering_guru.domain.models import TaskData, TaskState
from engineering_guru.persistence.journal import append_event
from engineering_guru.persistence.leases import (
    LeaseHeldError,
    LeaseLostError,
    TaskLease,
    acquire_lease,
    heartbeat_lease,
    release_lease,
)
from engineering_guru.persistence.models import (
    TaskLeaseRecord, TaskRecord, WorkflowEventRecord, utc_now,
)
from engineering_guru.application.services import _task_data

LOGGER = logging.getLogger(__name__)
_CLAIMABLE_STATES = (
    TaskState.READY.value,
    TaskState.IMPLEMENTING.value,
    TaskState.VERIFYING.value,
    TaskState.REVIEWING.value,
    TaskState.DELIVERING.value,
)


class TaskHandler(Protocol):
    def __call__(self, task: TaskData, lease: "LeaseGuard") -> None:
        """Process one task. Raise on failure; check the lease before side effects."""


@dataclass(frozen=True)
class WorkerConfig:
    worker_id: str
    lease_ttl: timedelta = timedelta(seconds=90)
    heartbeat_interval: timedelta = timedelta(seconds=20)
    poll_interval_seconds: float = 2.0
    max_concurrency: int = 2
    batch_size: int = 8
    max_attempts: int = 3
    retry_backoff_seconds: float = 30.0

    def __post_init__(self) -> None:
        if not self.worker_id.strip() or len(self.worker_id) > 80:
            raise ValueError("worker_id must contain 1 to 80 characters")
        if self.lease_ttl.total_seconds() <= 0:
            raise ValueError("lease_ttl must be positive")
        if self.heartbeat_interval.total_seconds() <= 0:
            raise ValueError("heartbeat_interval must be positive")
        if self.heartbeat_interval >= self.lease_ttl:
            raise ValueError("heartbeat_interval must be shorter than lease_ttl")
        if (
            self.poll_interval_seconds <= 0 or self.max_concurrency < 1
            or self.batch_size < 1 or self.max_attempts < 1
            or self.retry_backoff_seconds <= 0
        ):
            raise ValueError("poll, concurrency, batch, retry, and attempt limits must be positive")


@dataclass(frozen=True)
class WorkerRun:
    claimed: int
    succeeded: int
    failed: int
    lease_lost: int


class LeaseGuard:
    """Thread-safe lease identity passed to every side-effecting adapter."""

    def __init__(
        self,
        session_factory: sessionmaker,
        lease: TaskLease,
        *,
        ttl: timedelta,
        lost_event: threading.Event | None = None,
    ) -> None:
        self._session_factory = session_factory
        self.lease = lease
        self.ttl = ttl
        self._lost = lost_event or threading.Event()

    @property
    def lost(self) -> bool:
        return self._lost.is_set()

    def mark_lost(self) -> None:
        self._lost.set()

    def assert_owned(self) -> None:
        if self._lost.is_set():
            raise LeaseLostError("Worker has lost its task lease.")
        with self._session_factory() as session:
            current = session.scalar(
                select(TaskLeaseRecord).where(TaskLeaseRecord.task_id == self.lease.task_id)
            )
            now = datetime.now(timezone.utc)
            if (
                current is None
                or current.owner != self.lease.owner
                or current.fencing_token != self.lease.fencing_token
                or _utc(current.expires_at) <= now
            ):
                self._lost.set()
                raise LeaseLostError("Task lease is expired or owned by another worker.")

    def heartbeat(self) -> TaskLease:
        if self._lost.is_set():
            raise LeaseLostError("Worker has lost its task lease.")
        try:
            with self._session_factory() as session:
                renewed = heartbeat_lease(
                    session, self.lease.task_id, self.lease.owner,
                    self.lease.fencing_token, ttl=self.ttl,
                )
            self.lease = renewed
            return renewed
        except LeaseLostError:
            self._lost.set()
            raise


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class WorkerRuntime:
    """Polls durable tasks and processes them with bounded parallelism."""

    def __init__(
        self,
        session_factory: sessionmaker,
        handler: TaskHandler,
        config: WorkerConfig,
    ) -> None:
        self.session_factory = session_factory
        self.handler = handler
        self.config = config
        # A process-unique owner prevents two processes configured with the same
        # human-readable worker_id from sharing the idempotent same-owner lease.
        self.owner = f"{config.worker_id}:{uuid4().hex[:24]}"
        self._stop = threading.Event()

    @classmethod
    def with_generated_id(
        cls, session_factory: sessionmaker, handler: TaskHandler, **config,
    ) -> "WorkerRuntime":
        worker_id = f"{socket.gethostname()}-{uuid4().hex[:12]}"
        return cls(session_factory, handler, WorkerConfig(worker_id=worker_id, **config))

    def stop(self) -> None:
        """Request graceful shutdown; in-flight handlers finish or observe lease loss."""
        self._stop.set()

    def _retry_eligible(self, task_id: str) -> bool:
        with self.session_factory() as session:
            recent = session.scalars(
                select(WorkflowEventRecord)
                .where(
                    WorkflowEventRecord.task_id == task_id,
                    WorkflowEventRecord.event_type.in_(("worker_failed", "worker_succeeded")),
                )
                .order_by(desc(WorkflowEventRecord.sequence))
                .limit(self.config.max_attempts + 1)
            ).all()
        if not recent or recent[0].event_type == "worker_succeeded":
            return True
        failures = 0
        for event in recent:
            if event.event_type == "worker_succeeded":
                break
            failures += 1
        if failures >= self.config.max_attempts:
            return False
        latest_failure = _utc(recent[0].created_at)
        retry_at = latest_failure + timedelta(seconds=self.config.retry_backoff_seconds)
        return datetime.now(timezone.utc) >= retry_at

    def _claim_candidates(self) -> list[tuple[TaskData, TaskLease]]:
        eligible = _CLAIMABLE_STATES
        with self.session_factory() as session:
            records = session.scalars(
                select(TaskRecord)
                .outerjoin(TaskLeaseRecord, TaskLeaseRecord.task_id == TaskRecord.id)
                .where(
                    TaskRecord.state.in_(eligible),
                    or_(
                        TaskLeaseRecord.task_id.is_(None),
                        TaskLeaseRecord.expires_at <= utc_now(),
                    ),
                )
                .order_by(TaskRecord.created_at, TaskRecord.id)
                .limit(self.config.batch_size)
            ).all()
            snapshots = [_task_data(record) for record in records]

        claimed: list[tuple[TaskData, TaskLease]] = []
        for task in snapshots:
            if self._stop.is_set() or len(claimed) >= self.config.max_concurrency:
                break
            if not self._retry_eligible(task.id):
                continue
            try:
                with self.session_factory() as session:
                    lease = acquire_lease(
                        session, task.id, self.owner,
                        ttl=self.config.lease_ttl,
                    )
                claimed.append((task, lease))
            except LeaseHeldError:
                continue
        return claimed

    def _heartbeat_loop(self, guard: LeaseGuard, finished: threading.Event) -> None:
        interval = self.config.heartbeat_interval.total_seconds()
        while not finished.wait(interval):
            try:
                guard.heartbeat()
            except LeaseLostError:
                LOGGER.warning(
                    "worker_lease_lost",
                    extra={"task_id": guard.lease.task_id, "worker_id": self.config.worker_id},
                )
                return

    def _process(self, task: TaskData, lease: TaskLease) -> str:
        guard = LeaseGuard(self.session_factory, lease, ttl=self.config.lease_ttl)
        finished = threading.Event()
        heartbeat = threading.Thread(
            target=self._heartbeat_loop, args=(guard, finished),
            name=f"lease-heartbeat-{task.id[:8]}", daemon=True,
        )
        heartbeat.start()
        outcome = "succeeded"
        try:
            guard.assert_owned()
            self.handler(task, guard)
            guard.assert_owned()
        except LeaseLostError:
            outcome = "lease_lost"
        except Exception as exc:
            outcome = "failed"
            if guard.lost:
                outcome = "lease_lost"
            else:
                try:
                    guard.assert_owned()
                    outcome = "failed"
                    LOGGER.error(
                        "worker_task_failed",
                        extra={"task_id": task.id, "worker_id": self.config.worker_id,
                               "error_type": type(exc).__name__},
                    )
                    with self.session_factory() as session:
                        append_event(
                            session, task.id, "worker_failed",
                            {"error_type": type(exc).__name__},
                            actor=self.config.worker_id,
                            idempotency_key=f"worker-failed-{uuid4().hex}",
                        )
                        session.commit()
                except LeaseLostError:
                    outcome = "lease_lost"
                except Exception:
                    LOGGER.error(
                        "worker_failure_journal_write_failed",
                        extra={"task_id": task.id},
                    )
        finally:
            finished.set()
            heartbeat.join(timeout=self.config.heartbeat_interval.total_seconds() + 1)
            if not guard.lost:
                try:
                    with self.session_factory() as session:
                        if outcome == "succeeded":
                            append_event(
                                session, task.id, "worker_succeeded",
                                {"worker_id": self.config.worker_id},
                                actor=self.config.worker_id,
                                idempotency_key=f"worker-succeeded-{uuid4().hex}",
                            )
                        release_lease(
                            session, task.id, lease.owner, lease.fencing_token,
                            commit=False,
                        )
                        session.commit()
                except LeaseLostError:
                    outcome = "lease_lost"
                except Exception as exc:
                    outcome = "failed"
                    LOGGER.error(
                        "worker_lease_release_failed",
                        extra={"task_id": task.id, "error_type": type(exc).__name__},
                    )
        return outcome

    def run_once(self) -> WorkerRun:
        if self._stop.is_set():
            return WorkerRun(0, 0, 0, 0)
        claimed = self._claim_candidates()
        if not claimed:
            return WorkerRun(0, 0, 0, 0)
        outcomes: list[str] = []
        with ThreadPoolExecutor(max_workers=self.config.max_concurrency) as pool:
            futures = [pool.submit(self._process, task, lease) for task, lease in claimed]
            for future in as_completed(futures):
                outcomes.append(future.result())
        return WorkerRun(
            claimed=len(claimed),
            succeeded=outcomes.count("succeeded"),
            failed=outcomes.count("failed"),
            lease_lost=outcomes.count("lease_lost"),
        )

    def run_forever(self) -> None:
        """Poll until stop() is requested. Shutdown waits for current batch completion."""
        while not self._stop.is_set():
            self.run_once()
            self._stop.wait(self.config.poll_interval_seconds)
