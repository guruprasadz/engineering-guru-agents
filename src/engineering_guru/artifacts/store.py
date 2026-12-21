"""Filesystem-backed content-addressed artifact storage.

Artifacts are immutable. Their SHA-256 digest is both their identity and their
integrity check. The database/workflow layer should persist only ArtifactRef
metadata, never large artifact bodies.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class ArtifactRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    size_bytes: int = Field(ge=0)
    media_type: str = Field(min_length=1, max_length=160)


class ArtifactIntegrityError(Exception):
    """Stored bytes do not match the requested content digest."""


class FileSystemArtifactStore:
    """Store immutable artifacts below one operator-controlled directory."""

    def __init__(self, root: str | Path, *, max_artifact_bytes: int = 50_000_000) -> None:
        if max_artifact_bytes <= 0:
            raise ValueError("max_artifact_bytes must be positive.")
        self.root = Path(root).expanduser().resolve()
        self.max_artifact_bytes = max_artifact_bytes
        self.root.mkdir(parents=True, exist_ok=True)

    def _path_for(self, digest: str) -> Path:
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("Artifact digest must be a lowercase SHA-256 hex string.")
        return self.root / digest[:2] / digest[2:]

    def put(self, content: bytes, *, media_type: str = "application/octet-stream") -> ArtifactRef:
        if not isinstance(content, bytes):
            raise TypeError("Artifact content must be bytes.")
        if len(content) > self.max_artifact_bytes:
            raise ValueError("Artifact exceeds the configured size limit.")
        if not media_type.strip():
            raise ValueError("media_type must not be empty.")

        digest = hashlib.sha256(content).hexdigest()
        destination = self._path_for(digest)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            existing = destination.read_bytes()
            if hashlib.sha256(existing).hexdigest() != digest:
                raise ArtifactIntegrityError("Existing artifact failed its digest check.")
            return ArtifactRef(digest=digest, size_bytes=len(existing), media_type=media_type)

        fd, temporary_name = tempfile.mkstemp(prefix=".artifact-", dir=destination.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(temporary_name, destination)
            except FileExistsError:
                pass  # Another writer stored the same immutable digest first.
        finally:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass

        stored = destination.read_bytes()
        if hashlib.sha256(stored).hexdigest() != digest:
            raise ArtifactIntegrityError("Artifact failed verification after write.")
        return ArtifactRef(digest=digest, size_bytes=len(stored), media_type=media_type)

    def get(self, reference: ArtifactRef) -> bytes:
        path = self._path_for(reference.digest)
        try:
            content = path.read_bytes()
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"Artifact {reference.digest} was not found.") from exc
        if len(content) != reference.size_bytes:
            raise ArtifactIntegrityError("Artifact size does not match its reference.")
        if hashlib.sha256(content).hexdigest() != reference.digest:
            raise ArtifactIntegrityError("Artifact digest does not match its reference.")
        return content

    def exists(self, reference: ArtifactRef) -> bool:
        path = self._path_for(reference.digest)
        if not path.is_file():
            return False
        self.get(reference)
        return True
