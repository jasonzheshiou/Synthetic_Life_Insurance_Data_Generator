"""Domain layer: enums, constants, ID formats, exceptions, schemas, DataStore.

Depends only on the standard library, Pydantic, pandas/numpy types, and PyYAML
(for ``config_io``). This is the single source of truth for all rate tables
(see ``constants``).
"""

from experience.domain.datastore import DataStore
from experience.domain.enums import (
    BenefitType,
    ClaimOutcome,
    DiagnosisCategory,
    Gender,
    OccupationClass,
    TrendDirection,
)
from experience.domain.errors import (
    AnalysisError,
    ConfigurationError,
    ExperienceError,
    SimulationError,
    StorageError,
    ValidationError,
)
from experience.domain.registry import REGISTRY, BenefitDescriptor

__all__ = [
    "AnalysisError",
    "BenefitDescriptor",
    "BenefitType",
    "ClaimOutcome",
    "ConfigurationError",
    "DataStore",
    "DiagnosisCategory",
    "ExperienceError",
    "Gender",
    "OccupationClass",
    "REGISTRY",
    "SimulationError",
    "StorageError",
    "TrendDirection",
    "ValidationError",
]
