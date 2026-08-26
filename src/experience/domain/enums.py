"""Enumerations shared across the domain layer.

All enums use ``StrEnum`` so their values serialize cleanly to YAML, JSON, and
parquet and match the original project's string vocabulary verbatim.
"""

from enum import StrEnum


class BenefitType(StrEnum):
    """The four benefit lines modelled by the generator."""

    DEATH = "Death"
    CI = "CI"
    TPD = "TPD"
    IP = "IP"


class Gender(StrEnum):
    MALE = "Male"
    FEMALE = "Female"


class OccupationClass(StrEnum):
    PROFESSIONAL = "Professional"
    WHITE_COLLAR = "White Collar"
    LIGHT_MANUAL = "Light Manual"
    BLUE_COLLAR = "Blue Collar"
    HEAVY_MANUAL = "Heavy Manual"
    HAZARDOUS = "Hazardous"
    HOMEMAKER = "Homemaker"


class DiagnosisCategory(StrEnum):
    MUSCULOSKELETAL = "Musculoskeletal"
    MENTAL_HEALTH = "Mental Health"
    CANCER = "Cancer"
    CARDIOVASCULAR = "Cardiovascular"
    NEUROLOGICAL = "Neurological"
    INJURY_ACCIDENT = "Injury/Accident"
    OTHER = "Other"


class ClaimOutcome(StrEnum):
    ACCEPTED = "Accepted"
    DECLINED = "Declined"
    WITHDRAWN = "Withdrawn"
    PENDING = "Pending"


class TrendDirection(StrEnum):
    INCREASING = "increasing"
    DECREASING = "decreasing"
    FLAT = "flat"
