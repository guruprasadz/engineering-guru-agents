"""Readiness diagnostics for local control-plane dependencies."""

from __future__ import annotations

import shutil
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.engine import Engine

from engineering_guru.artifacts.store import ArtifactIntegrityError, FileSystemArtifactStore


class ComponentHealth(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    status: str
    detail: str


class HealthReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: str
    components: tuple[ComponentHealth, ...]


def run_diagnostics(
    engine: Engine,
    *,
    artifact_root: str | Path | None = None,
    require_docker: bool = False,
) -> HealthReport:
    """Check database and artifact durability; Docker is optional unless requested."""
    components: list[ComponentHealth] = []
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        components.append(ComponentHealth(
            name="database", status="healthy", detail="Database connection succeeded."
        ))
    except SQLAlchemyError:
        components.append(ComponentHealth(
            name="database", status="unhealthy", detail="Database connection failed."
        ))

    if artifact_root is not None:
        try:
            store = FileSystemArtifactStore(artifact_root)
            probe = b"engineering-guru-readiness-probe"
            reference = store.put(probe, media_type="application/vnd.ega.health-probe")
            if store.get(reference) != probe:
                raise OSError("Artifact read-back did not match.")
            components.append(ComponentHealth(
                name="artifact_store", status="healthy",
                detail="Artifact write and integrity-checked read succeeded.",
            ))
        except (OSError, ValueError, ArtifactIntegrityError):
            components.append(ComponentHealth(
                name="artifact_store", status="unhealthy",
                detail="Artifact storage write/read check failed.",
            ))

    docker_path = shutil.which("docker")
    if docker_path:
        components.append(ComponentHealth(
            name="docker_cli", status="available", detail="Docker CLI is present."
        ))
    elif require_docker:
        components.append(ComponentHealth(
            name="docker_cli", status="unhealthy", detail="Docker CLI is required but unavailable."
        ))
    else:
        components.append(ComponentHealth(
            name="docker_cli", status="not_configured",
            detail="Docker CLI is optional for this control-plane process.",
        ))

    unhealthy = any(component.status == "unhealthy" for component in components)
    return HealthReport(status="unhealthy" if unhealthy else "healthy", components=tuple(components))
