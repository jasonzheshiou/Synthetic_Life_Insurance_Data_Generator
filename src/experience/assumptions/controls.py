"""Date-bounded control segments (HANDOVER.md §6b).

All controls are segmented by date range; there are no bare global scalar
multipliers. Composition rule (documented, enforced in ``rates``):

- For a given benefit and date, the rate multiplier is
  ``1 + (drift_factor - 1) + sum(shock factors - 1)`` — i.e. each control's
  *excess over baseline* composes additively, so every neutral value
  (slope 0, factor 1.0, sigma 0) is an exact no-op and effects are observable
  per control without double counting.
- Volatility noise multiplies the result: ``multiplier * rng.normal(1, sigma)``,
  drawn once per (benefit, year).
- Overlapping segments of the same type: the latest-defined segment wins.
- A date outside all segments contributes baseline (factor 1.0 / sigma 0.0).
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator

from experience.domain.enums import BenefitType, DiagnosisCategory


class _Segment(BaseModel):
    model_config = ConfigDict(frozen=True)

    start_date: date
    end_date: date

    @field_validator("end_date")
    @classmethod
    def _window_valid(cls, v: date, info) -> date:
        start = info.data.get("start_date")
        if start is not None and v < start:
            raise ValueError(f"end_date {v} before start_date {start}")
        return v

    def covers(self, d: date) -> bool:
        """True if ``d`` falls inside this segment's window (inclusive)."""
        return self.start_date <= d <= self.end_date


class DriftSegment(_Segment):
    """Linear trend: factor(d) = 1 + slope_per_year * years since start_date."""

    benefit: BenefitType | None = None  # None -> applies to all benefits
    slope_per_year: float = Field(ge=-0.9, le=5.0)


class VolatilitySegment(_Segment):
    """Per-year noise: sigma of rng.normal(1.0, sigma) on the rate multiplier."""

    benefit: BenefitType | None = None
    sigma: float = Field(ge=0.0, le=1.0)


class ShockSegment(_Segment):
    """Named jump: per-benefit multiplicative factors over a window."""

    name: str = Field(min_length=1)
    factors: dict[BenefitType, float] = Field(default_factory=dict)

    @field_validator("factors")
    @classmethod
    def _positive_factors(cls, v: dict[BenefitType, float]) -> dict[BenefitType, float]:
        for benefit, factor in v.items():
            if factor <= 0:
                raise ValueError(f"shock factor for {benefit.value} must be > 0")
        return v


class RecoverySegment(_Segment):
    """IP recovery scaling: per-diagnosis multipliers on monthly recovery rates.

    Applies to claims whose onset date falls inside the window.
    """

    factors: dict[DiagnosisCategory, float] = Field(default_factory=dict)

    @field_validator("factors")
    @classmethod
    def _positive_factors(cls, v: dict[DiagnosisCategory, float]) -> dict[DiagnosisCategory, float]:
        for diagnosis, factor in v.items():
            if factor <= 0:
                raise ValueError(f"recovery factor for {diagnosis.value} must be > 0")
        return v
