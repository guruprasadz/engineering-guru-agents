"""Validated domain contracts shared across application boundaries."""

from datetime import datetime
from enum import StrEnum
from pydantic import BaseModel, ConfigDict, Field


class TaskState(StrEnum):
    RECEIVED = "RECEIVED"
    DISCOVERY = "DISCOVERY"
    SPECIFICATION = "SPECIFICATION"
    PLANNING = "PLANNING"
    READY = "READY"
    IMPLEMENTING = "IMPLEMENTING"
    VERIFYING = "VERIFYING"
    REVIEWING = "REVIEWING"
    DELIVERING = "DELIVERING"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ProjectData(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str = Field(min_length=1, max_length=120)
    repository_url: str = Field(min_length=1, max_length=2048)
    created_at: datetime


class TaskData(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    project_id: str
    objective: str = Field(min_length=1, max_length=20_000)
    state: TaskState
    state_version: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime


class StateTransition(BaseModel):
    model_config = ConfigDict(frozen=True)

    task_id: str
    from_state: TaskState
    to_state: TaskState
    expected_version: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=2000)
