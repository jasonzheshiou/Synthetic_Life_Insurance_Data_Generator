"""Layer A — base actual rates.

These tables drive the *simulated actuals only*: claim counts (incidence),
claim attributes (diagnosis mix, specific diagnoses) and simulated terminations
(base recovery curves, before any ``ip_recovery`` knob). They are never used to
compute Expected — that is strictly Layer B (``actuarial.py``).

The model is frozen and fully typed so it can be loaded from / saved to YAML or
JSON for user tweaking (see ``rates.io``) without touching code.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from experience.domain.enums import BenefitType, DiagnosisCategory
from experience.rates._ported_tables import (
    BASE_RATE_DEFAULTS,
    CI_AGE_RATES_PER_1000,
    CI_DIAGNOSIS_MIX_RAW,
    DEATH_AGE_RATES_PER_1000,
    GENDER_FACTORS,
    IP_AGE_RATES_PER_1000,
    IP_DIAGNOSIS_MIX_RAW,
    IP_RECOVERY_CURVES_RAW,
    OCCUPATION_CLASSES_RAW,
    SPECIFIC_DIAGNOSES_RAW,
    TPD_AGE_RATES_PER_1000,
    TPD_DIAGNOSIS_MIX_RAW,
)
from experience.rates.incidence_model import IncidenceModel

TrendDirection = Literal["increasing", "decreasing", "flat"]


class OccupationSpec(BaseModel):
    """Population selection weight + per-benefit incidence multipliers."""

    model_config = ConfigDict(frozen=True)

    weight: float = Field(ge=0.0)
    death_mult: float = Field(gt=0.0)
    ci_mult: float = Field(gt=0.0)
    tpd_mult: float = Field(gt=0.0)
    ip_mult: float = Field(gt=0.0)

    def to_multipliers(self) -> dict[BenefitType, float]:
        """Per-benefit incidence multipliers (used by both rate layers)."""
        return {
            BenefitType.DEATH: self.death_mult,
            BenefitType.CI: self.ci_mult,
            BenefitType.TPD: self.tpd_mult,
            BenefitType.IP: self.ip_mult,
        }


class DiagnosisMixSpec(BaseModel):
    """Diagnosis-category mix for claim attribute assignment."""

    model_config = ConfigDict(frozen=True)

    weight: float = Field(ge=0.0)
    avg_age: int = Field(ge=18, le=95)
    trend: TrendDirection


class BaseRates(BaseModel):
    """Layer A: base generation rates (drive simulated ACTUALS only)."""

    model_config = ConfigDict(frozen=True)

    #: Incidence age-rate tables per 1,000 exposed person-years.
    incidence_age_tables: dict[BenefitType, dict[int, float]]
    #: Fallback rate for ages missing from a table (Death interpolates instead).
    incidence_default_rates: dict[BenefitType, float]
    #: Female / male rate factor per benefit.
    gender_factors: dict[BenefitType, float]
    #: Occupation selection weights + per-benefit multipliers.
    occupation_classes: dict[str, OccupationSpec]
    #: Diagnosis mix for CI/TPD/IP claim attribute assignment.
    diagnosis_mix: dict[BenefitType, dict[DiagnosisCategory, DiagnosisMixSpec]]
    #: Specific diagnoses available under each category.
    specific_diagnoses: dict[DiagnosisCategory, list[str]]
    #: Base monthly recovery curves (drive simulated IP terminations pre-knob).
    base_recovery_curves: dict[BenefitType, dict[DiagnosisCategory, list[float]]]

    @property
    def incidence_model(self) -> IncidenceModel:
        """Numeric view consumed by the actual-generation code path."""
        return IncidenceModel(
            age_tables=self.incidence_age_tables,
            default_rates=self.incidence_default_rates,
            gender_factors=self.gender_factors,
            occupation_multipliers={
                occ: spec.to_multipliers() for occ, spec in self.occupation_classes.items()
            },
        )


def _mix(
    raw: dict[DiagnosisCategory, dict[str, float | str]],
) -> dict[DiagnosisCategory, DiagnosisMixSpec]:
    return {
        k: DiagnosisMixSpec(weight=float(v["weight"]), avg_age=int(v["avg_age"]), trend=v["trend"])  # type: ignore[arg-type]
        for k, v in raw.items()
    }


DEFAULT_BASE_RATES = BaseRates(
    incidence_age_tables={
        BenefitType.DEATH: DEATH_AGE_RATES_PER_1000,
        BenefitType.CI: CI_AGE_RATES_PER_1000,
        BenefitType.TPD: TPD_AGE_RATES_PER_1000,
        BenefitType.IP: IP_AGE_RATES_PER_1000,
    },
    incidence_default_rates=dict(BASE_RATE_DEFAULTS),
    gender_factors=dict(GENDER_FACTORS),
    occupation_classes={k: OccupationSpec(**v) for k, v in OCCUPATION_CLASSES_RAW.items()},
    diagnosis_mix={
        BenefitType.CI: _mix(CI_DIAGNOSIS_MIX_RAW),
        BenefitType.TPD: _mix(TPD_DIAGNOSIS_MIX_RAW),
        BenefitType.IP: _mix(IP_DIAGNOSIS_MIX_RAW),
    },
    specific_diagnoses=dict(SPECIFIC_DIAGNOSES_RAW),
    base_recovery_curves={
        BenefitType.IP: dict(IP_RECOVERY_CURVES_RAW),
    },
)
