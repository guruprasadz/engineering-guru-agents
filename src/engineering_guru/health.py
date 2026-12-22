"""Readiness diagnostics for control-plane and isolated execution dependencies."""

from __future__ import annotations

import shutil
import subprocess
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


def _docker_readiness(docker_path: str, *, execution_image: str | None) -> list[ComponentHealth]:
    """Verify daemon access and, when configured, availability of the pinned image."""
    try:
        result = subprocess.run(
            [docker_path, "info", "--format", "{{.ServerVersion}}"],
            text=True, capture_output=True, check=False, timeout=8,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return [ComponentHealth(
            name="docker_daemon", status="unhealthy",
            detail="Docker CLI exists but the daemon did not respond within the readiness timeout.",
        )]
    if result.returncode != 0 or not result.stdout.strip():
        return [ComponentHealth(
            name="docker_daemon", status="unhealthy",
            detail="Docker daemon is unavailable or the current operator lacks daemon access.",
        )]
    components = [ComponentHealth(
        name="docker_daemon", status="healthy",
        detail="Docker daemon responded to an informational request.",
    )]
    if execution_image:
        try:
            inspected = subprocess.run(
                [docker_path, "image", "inspect", "--format", "{{.Id}}", execution_image],
                text=True, capture_output=True, check=False, timeout=8,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired):
            inspected = None
        if inspected is None or inspected.returncode != 0 or not inspected.stdout.strip():
            components.append(ComponentHealth(
                name="execution_image", status="unhealthy",
                detail="Configured digest-pinned execution image is not available locally.",
            ))
        else:
            components.append(ComponentHealth(
                name="execution_image", status="healthy",
                detail="Configured execution image is present locally.",
            ))
    else:
        components.append(ComponentHealth(
            name="execution_image", status="not_configured",
            detail="No execution image was configured for readiness validation.",
        ))
    return components


def run_diagnostics(
    engine: Engine,
    *,
    artifact_root: str | Path | None = None,
    require_docker: bool = False,
    execution_image: str | None = None,
) -> HealthReport:
    """Check database, artifact durability, Docker daemon, and optional image presence."""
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
        components.extend(_docker_readiness(docker_path, execution_image=execution_image))
    elif require_docker:
        components.append(ComponentHealth(
            name="docker_daemon", status="unhealthy",
            detail="Docker CLI is required but unavailable.",
        ))
    else:
        components.append(ComponentHealth(
            name="docker_daemon", status="not_configured",
            detail="Docker CLI is optional for this control-plane process.",
        ))
    unhealthy = any(component.status == "unhealthy" for component in components)
    return HealthReport(status="unhealthy" if unhealthy else "healthy", components=tuple(components))
