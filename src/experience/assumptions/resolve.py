"""Pure resolution of date-bounded control segments (no RNG, no I/O).

Composition rule (see ``controls`` module docstring): for a benefit and date,
the deterministic rate multiplier is

    1 + (drift_factor - 1) + sum(shock factors - 1)

so every neutral value is an exact no-op. Volatility noise multiplies this
result and is drawn once per (benefit, year) by the simulation layer.
"""

from __future__ import annotations

from datetime import date

from experience.assumptions.controls import (
    DriftSegment,
    RecoverySegment,
    ShockSegment,
    VolatilitySegment,
)
from experience.domain.enums import BenefitType, DiagnosisCategory


def drift_factor(segments: list[DriftSegment], benefit: BenefitType, d: date) -> float:
    """Linear-trend factor at ``d``; latest-defined covering segment wins."""
    best: DriftSegment | None = None
    for seg in segments:
        if seg.covers(d) and (seg.benefit is None or seg.benefit == benefit):
            best = seg
    if best is None:
        return 1.0
    years = (d - best.start_date).days / 365.25
    return 1.0 + best.slope_per_year * years


def shock_excess(segments: list[ShockSegment], benefit: BenefitType, d: date) -> float:
    """Sum of (factor - 1) over all covering shocks naming this benefit."""
    total = 0.0
    for seg in segments:
        if not seg.covers(d):
            continue
        factor = seg.factors.get(benefit)
        if factor is not None:
            total += factor - 1.0
    return total


def volatility_sigma(segments: list[VolatilitySegment], benefit: BenefitType, d: date) -> float:
    """Sigma of the latest-defined covering segment (benefit-specific or global)."""
    best: VolatilitySegment | None = None
    for seg in segments:
        if seg.covers(d) and (seg.benefit is None or seg.benefit == benefit):
            best = seg
    return best.sigma if best is not None else 0.0


def recovery_multiplier(
    segments: list[RecoverySegment], diagnosis: DiagnosisCategory, onset: date
) -> float:
    """IP recovery scaling for a claim with the given onset; latest wins."""
    best: RecoverySegment | None = None
    for seg in segments:
        if seg.covers(onset):
            best = seg
    if best is None:
        return 1.0
    return best.factors.get(diagnosis, 1.0)
