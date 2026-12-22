# Phase 31: crash-safe workspace recovery

## Goal

A checkpoint must preserve more than the Git diff. Git diffs do not contain untracked file contents, so a restarted worker could otherwise find the worktree but lose generated files that had not yet been added to Git.

## Changes

- Checkpoints now store a bounded gzip-compressed TAR artifact containing the contents of every untracked regular file.
- The manifest records the artifact reference alongside the existing untracked path inventory.
- Recovery verifies the archive against the manifest and restores only missing files.
- Recovery never overwrites an existing path and rejects absolute paths, parent traversal, duplicate entries, symlinks, hard links, and non-regular archive entries.
- Checkpoint manifest replacement now fsyncs the containing directory after the atomic rename, improving durability across host crashes.
- Existing manifests remain readable because the new archive reference is optional.

## Limits

The archive shares the configured maximum checkpoint byte budget. Symlinks and special files are rejected rather than followed or recreated. This is deliberate: recovery fails closed instead of trusting arbitrary filesystem object types.

## Validation

Tests cover checkpointing and restoring deleted untracked files, existing workspace recovery, missing worktrees, duplicate workspaces, and lease fencing.
