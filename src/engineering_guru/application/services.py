"""Application use cases for projects, tasks, and durable transitions."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from engineering_guru.domain.errors import ConflictError, NotFoundError
from engineering_guru.domain.models import ProjectData, StateTransition, TaskData, TaskState
from engineering_guru.persistence.journal import append_event
from engineering_guru.persistence.models import ProjectRecord, StateEventRecord, TaskRecord, utc_now
from engineering_guru.workflow.transitions import validate_transition


def _project_data(record: ProjectRecord) -> ProjectData:
    return ProjectData(
        id=record.id, name=record.name, repository_url=record.repository_url,
        created_at=record.created_at,
    )


def _task_data(record: TaskRecord) -> TaskData:
    return TaskData(
        id=record.id, project_id=record.project_id, objective=record.objective,
        state=TaskState(record.state), state_version=record.state_version,
        created_at=record.created_at, updated_at=record.updated_at,
    )


def create_project(session: Session, name: str, repository_url: str) -> ProjectData:
    clean_name = name.strip()
    clean_url = repository_url.strip()
    if not clean_name or not clean_url:
        raise ValueError("Project name and repository URL must not be empty.")
    record = ProjectRecord(name=clean_name, repository_url=clean_url)
    session.add(record)
    session.commit()
    session.refresh(record)
    return _project_data(record)


def get_project(session: Session, project_id: str) -> ProjectData:
    record = session.get(ProjectRecord, project_id)
    if record is None:
        raise NotFoundError(f"Project {project_id} was not found.")
    return _project_data(record)


def list_projects(session: Session) -> list[ProjectData]:
    records = session.scalars(select(ProjectRecord).order_by(ProjectRecord.created_at)).all()
    return [_project_data(record) for record in records]


def create_task(session: Session, project_id: str, objective: str) -> TaskData:
    project = session.get(ProjectRecord, project_id)
    if project is None:
        raise NotFoundError(f"Project {project_id} was not found.")
    clean_objective = objective.strip()
    if not clean_objective:
        raise ValueError("Task objective must not be empty.")
    record = TaskRecord(project_id=project_id, objective=clean_objective)
    session.add(record)
    session.flush()
    session.add(StateEventRecord(
        task_id=record.id, from_state="NONE", to_state=TaskState.RECEIVED.value,
        from_version=-1, to_version=0, reason="Task created",
    ))
    append_event(
        session, record.id, "task_created",
        {"objective": clean_objective, "project_id": project_id},
        actor="system", from_state=None, to_state=TaskState.RECEIVED.value,
        idempotency_key="task-created",
    )
    session.commit()
    session.refresh(record)
    return _task_data(record)


def get_task(session: Session, task_id: str) -> TaskData:
    record = session.get(TaskRecord, task_id)
    if record is None:
        raise NotFoundError(f"Task {task_id} was not found.")
    return _task_data(record)


def transition_task(
    session: Session,
    transition: StateTransition,
    *,
    actor: str = "user",
    idempotency_key: str | None = None,
    correlation_id: str | None = None,
) -> TaskData:
    from engineering_guru.persistence.models import WorkflowEventRecord

    if idempotency_key:
        existing = session.scalar(select(WorkflowEventRecord).where(
            WorkflowEventRecord.task_id == transition.task_id,
            WorkflowEventRecord.idempotency_key == idempotency_key,
        ))
        if existing is not None:
            expected = (transition.from_state.value, transition.to_state.value, transition.reason)
            payload = __import__("json").loads(existing.payload)
            actual = (existing.from_state, existing.to_state, payload.get("reason"))
            if existing.event_type != "state_transition" or actual != expected:
                raise ConflictError("Idempotency key was already used for a different operation.")
            return get_task(session, transition.task_id)

    record = session.get(TaskRecord, transition.task_id)
    if record is None:
        raise NotFoundError(f"Task {transition.task_id} was not found.")

    current = TaskState(record.state)
    if current != transition.from_state:
        raise ConflictError(
            f"Expected state {transition.from_state.value}, but task is {current.value}."
        )
    if record.state_version != transition.expected_version:
        raise ConflictError(
            f"Expected version {transition.expected_version}, but task is at {record.state_version}."
        )
    validate_transition(current, transition.to_state)

    next_version = record.state_version + 1
    result = session.execute(
        update(TaskRecord)
        .where(
            TaskRecord.id == transition.task_id,
            TaskRecord.state_version == transition.expected_version,
            TaskRecord.state == transition.from_state.value,
        )
        .values(
            state=transition.to_state.value,
            state_version=next_version,
            updated_at=utc_now(),
        )
    )
    if result.rowcount != 1:
        session.rollback()
        raise ConflictError("Task changed concurrently; reload it before retrying.")

    session.add(StateEventRecord(
        task_id=record.id,
        from_state=current.value,
        to_state=transition.to_state.value,
        from_version=transition.expected_version,
        to_version=next_version,
        reason=transition.reason,
    ))
    append_event(
        session, transition.task_id, "state_transition",
        {"reason": transition.reason, "from_version": transition.expected_version,
         "to_version": next_version},
        actor=actor, idempotency_key=idempotency_key, correlation_id=correlation_id,
        from_state=current.value, to_state=transition.to_state.value,
    )
    session.commit()
    session.expire(record)
    return get_task(session, transition.task_id)



def save_repository_profile(session: Session, project_id: str, profile):
    """Persist one immutable profile snapshot per project and inspected commit."""
    import json
    from engineering_guru.persistence.models import RepositoryProfileRecord

    if session.get(ProjectRecord, project_id) is None:
        raise NotFoundError(f"Project {project_id} was not found.")
    existing = session.scalar(select(RepositoryProfileRecord).where(
        RepositoryProfileRecord.project_id == project_id,
        RepositoryProfileRecord.commit_sha == profile.commit_sha,
    ))
    if existing is not None:
        if json.loads(existing.profile_json) != profile.model_dump(mode="json"):
            raise ConflictError("A different profile already exists for this repository commit.")
        return existing
    record = RepositoryProfileRecord(
        project_id=project_id, commit_sha=profile.commit_sha,
        profile_json=json.dumps(profile.model_dump(mode="json"), sort_keys=True),
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def get_repository_profile(session: Session, project_id: str, commit_sha: str | None = None):
    """Return the latest profile, or the snapshot for an exact commit."""
    from engineering_guru.persistence.models import RepositoryProfileRecord

    query = select(RepositoryProfileRecord).where(
        RepositoryProfileRecord.project_id == project_id
    )
    if commit_sha:
        query = query.where(RepositoryProfileRecord.commit_sha == commit_sha)
    else:
        query = query.order_by(RepositoryProfileRecord.created_at.desc())
    record = session.scalar(query.limit(1))
    if record is None:
        raise NotFoundError(f"No repository profile was found for project {project_id}.")
    return record


def list_repository_profiles(session: Session, project_id: str):
    from engineering_guru.persistence.models import RepositoryProfileRecord

    if session.get(ProjectRecord, project_id) is None:
        raise NotFoundError(f"Project {project_id} was not found.")
    return session.scalars(select(RepositoryProfileRecord).where(
        RepositoryProfileRecord.project_id == project_id
    ).order_by(RepositoryProfileRecord.created_at.desc())).all()
