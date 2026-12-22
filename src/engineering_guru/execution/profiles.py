"""Operator-controlled, per-project execution profiles with immutable safety bounds."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from engineering_guru.execution.contracts import ResourceLimits


class ProjectExecutionProfile(BaseModel):
    """Execution choices that may vary by project without relaxing isolation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    image: str = Field(min_length=1, max_length=512)
    verification_commands: tuple[tuple[str, ...], ...] = Field(min_length=1, max_length=4)
    resources: ResourceLimits = Field(default_factory=ResourceLimits)
    command_timeout_seconds: int = Field(default=900, ge=1, le=3600)

    @field_validator("image")
    @classmethod
    def digest_pinned_image(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9./:_-]+@sha256:[0-9a-f]{64}", value):
            raise ValueError("Project execution images must be pinned by an immutable sha256 digest.")
        return value

    @field_validator("verification_commands")
    @classmethod
    def validate_commands(cls, commands: tuple[tuple[str, ...], ...]):
        if not commands:
            raise ValueError("At least one verification command is required.")
        for command in commands:
            if not command or len(command) > 128 or any(
                not part or not part.strip() or "\0" in part for part in command
            ):
                raise ValueError("Verification commands must be non-empty argv arrays.")
        return commands


def load_project_execution_profiles(raw: str | None) -> dict[str, ProjectExecutionProfile]:
    """Parse the centrally managed project-id to profile JSON mapping."""
    if not raw:
        return {}
    try:
        payload: Any = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("EGA_PROJECT_EXECUTION_PROFILES must be valid JSON.") from exc
    if not isinstance(payload, dict) or len(payload) > 500:
        raise ValueError("Project execution profiles must be an object with at most 500 projects.")
    profiles: dict[str, ProjectExecutionProfile] = {}
    for project_id, value in payload.items():
        if not isinstance(project_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", project_id):
            raise ValueError("Execution profile keys must be valid project identifiers.")
        profiles[project_id] = ProjectExecutionProfile.model_validate(value)
    return profiles
