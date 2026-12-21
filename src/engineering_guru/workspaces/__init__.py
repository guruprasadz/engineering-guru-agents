"""Task-scoped Git workspaces and recoverable execution checkpoints."""

from engineering_guru.workspaces.manager import (
    WorkspaceCheckpoint, WorkspaceHandle, WorkspaceManager,
)

__all__ = ["WorkspaceCheckpoint", "WorkspaceHandle", "WorkspaceManager"]
