"""Stable application/domain errors."""


class EngineeringGuruError(Exception):
    """Base class for expected application errors."""


class NotFoundError(EngineeringGuruError):
    """A requested project or task does not exist."""


class ConflictError(EngineeringGuruError):
    """A state transition conflicts with the current persisted version."""


class InvalidTransitionError(EngineeringGuruError):
    """A requested task state transition is not permitted."""
