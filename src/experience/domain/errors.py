"""Typed exception hierarchy.

Core functions raise these; they never return empty DataFrames to signal
failure (HANDOVER.md §7 error policy). Only the UI adapter catches and displays.
"""


class ExperienceError(Exception):
    """Base class for all errors raised by the experience package."""


class ConfigurationError(ExperienceError):
    """Invalid or inconsistent ``Assumptions`` configuration."""


class ValidationError(ExperienceError):
    """Data failed a domain-level validation rule (IDs, ranges, consistency)."""


class SimulationError(ExperienceError):
    """A generator failed to produce data for its benefit line."""


class AnalysisError(ExperienceError):
    """An analysis step received inputs it cannot process."""


class StorageError(ExperienceError):
    """Reading or writing a DataStore failed."""
