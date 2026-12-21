"""Validated, provider-neutral execution contracts."""

from enum import StrEnum
from pathlib import Path, PurePosixPath
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EnvironmentStatus(StrEnum):
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    MISSING = "MISSING"


class ResourceLimits(BaseModel):
    model_config = ConfigDict(frozen=True)

    cpu_cores: float = Field(default=2.0, gt=0, le=8)
    memory_mb: int = Field(default=2048, ge=256, le=32768)
    pids_limit: int = Field(default=256, ge=32, le=4096)


class EnvironmentRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    task_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._-]+$")
    workspace_path: Path
    image: str = Field(min_length=1, max_length=512)
    resources: ResourceLimits = Field(default_factory=ResourceLimits)

    @field_validator("image")
    @classmethod
    def require_digest_pinned_image(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9./:_-]+@sha256:[0-9a-f]{64}", value):
            raise ValueError("Execution images must be pinned by an immutable sha256 digest.")
        return value


class EnvironmentHandle(BaseModel):
    model_config = ConfigDict(frozen=True)

    environment_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    task_id: str
    image: str


class CommandRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    argv: tuple[str, ...] = Field(min_length=1, max_length=128)
    working_directory: str = "."
    environment: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=300, ge=1, le=3600)

    @field_validator("argv")
    @classmethod
    def validate_arguments(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item or "\x00" in item for item in value):
            raise ValueError("Command arguments must be non-empty and contain no NUL bytes.")
        return value

    @field_validator("working_directory")
    @classmethod
    def validate_working_directory(cls, value: str) -> str:
        path = PurePosixPath(value)
        if path.is_absolute() or any(part in {".", ".."} for part in path.parts if part != "."):
            raise ValueError("Working directory must be relative to the workspace and cannot traverse parents.")
        if "\x00" in value:
            raise ValueError("Working directory cannot contain NUL bytes.")
        return "." if value in {"", "."} else str(path)

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, value: dict[str, str]) -> dict[str, str]:
        allowed = {"CI", "LANG", "LC_ALL", "TZ", "PYTHONUNBUFFERED"}
        unknown = set(value) - allowed
        if unknown:
            raise ValueError(f"Environment variables are not allowlisted: {', '.join(sorted(unknown))}")
        if any("\x00" in key or "\x00" in item for key, item in value.items()):
            raise ValueError("Environment keys and values cannot contain NUL bytes.")
        return value


class CommandResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    argv: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float = Field(ge=0)


class EnvironmentInspection(BaseModel):
    model_config = ConfigDict(frozen=True)

    environment_id: str
    status: EnvironmentStatus
