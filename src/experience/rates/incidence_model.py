"""Shared numeric view of an incidence rate layer.

Both Layer A (``BaseRates``) and Layer B (``ActuarialAssumptions``) expose their
incidence tables through this small frozen dataclass so the simulation and
analysis code has exactly one code path for cell expectations — it just receives
a different model depending on which side of the A/E it is computing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from experience.domain.enums import BenefitType


@dataclass(frozen=True)
class IncidenceModel:
    """Incidence rate inputs for one layer (base actuals or actuarial)."""

    age_tables: dict[BenefitType, dict[int, float]]
    default_rates: dict[BenefitType, float]
    gender_factors: dict[BenefitType, float]
    occupation_multipliers: dict[str, dict[BenefitType, float]] = field(default_factory=dict)

    def age_rate(self, benefit: BenefitType, age: int) -> float:
        """Rate per 1,000 at ``age`` (Death interpolates; others lookup+default)."""
        table = self.age_tables[benefit]
        if benefit is BenefitType.DEATH:
            return _interpolate(table, age)
        return table.get(age, self.default_rates.get(benefit, 1.0))

    def age_rate_array(self, benefit: BenefitType, ages: np.ndarray) -> np.ndarray:
        """Vectorised rate per 1,000 for an array of (float) attained ages."""
        table = self.age_tables[benefit]
        if benefit is BenefitType.DEATH:
            return _interpolate_array(table, ages)
        sorted_ages = sorted(table)
        rates = np.array([table[a] for a in sorted_ages], dtype=np.float64)
        interp = np.interp(ages, sorted_ages, rates)
        # Lookup semantics: exact ages use the table value; out-of-range ages
        # fall back to the layer's default rate (original get_*_rate behaviour).
        fallback = self.default_rates.get(benefit, 1.0)
        return np.where((ages >= sorted_ages[0]) & (ages <= sorted_ages[-1]), interp, fallback)

    def gender_factor(self, benefit: BenefitType, genders: np.ndarray) -> np.ndarray:
        """Female/male rate factor array."""
        f = self.gender_factors.get(benefit, 1.0)
        return np.where(genders == "Female", f, 1.0).astype(np.float64)

    def occupation_multiplier(self, benefit: BenefitType, occ_classes: np.ndarray) -> np.ndarray:
        """Per-benefit occupation multiplier array (missing occupations -> 1.0)."""
        return np.array(
            [self.occupation_multipliers.get(str(o), {}).get(benefit, 1.0) for o in occ_classes]
        )


def _interpolate(table: dict[int, float], age: int) -> float:
    """Linear interpolation with clamped extrapolation (original get_death_rate)."""
    if age in table:
        return table[age]
    sorted_ages = sorted(table)
    if age < sorted_ages[0]:
        return table[sorted_ages[0]]
    if age > sorted_ages[-1]:
        return table[sorted_ages[-1]]
    lower = max(a for a in sorted_ages if a <= age)
    upper = min(a for a in sorted_ages if a >= age)
    t = (age - lower) / (upper - lower)
    return table[lower] + t * (table[upper] - table[lower])


def _interpolate_array(table: dict[int, float], ages: np.ndarray) -> np.ndarray:
    sorted_ages = sorted(table)
    rates = np.array([table[a] for a in sorted_ages], dtype=np.float64)
    return np.interp(ages, sorted_ages, rates)
