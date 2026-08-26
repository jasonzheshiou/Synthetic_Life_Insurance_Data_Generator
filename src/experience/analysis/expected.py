"""Expected claim counts (the expected basis for A/E).

The expected basis is the *base* rate tables applied to exposure and scaled so
that total expected claims equal the target — user controls are deliberately
excluded, so at the baseline A/E ~= 1 by construction while controls produce
observable deviations inside their windows (HANDOVER.md §6c/§9a).

The per-cell expected counts themselves come from
``simulation.benchmarks.expected_counts`` (Layer B applied to exposure, with
optional ``calibrate_to_target`` scaling); ``analysis.ae`` consumes them
directly. This module additionally provides the ``auto_calibrate`` basis
(opt-in): it re-anchors per-(age, gender, year) expected counts to actual
accepted claims for sanity/regression checking only.
"""

from __future__ import annotations

import numpy as np

from experience.domain.enums import BenefitType


def auto_calibrate(
    benefit: BenefitType,
    actual_by_cell: np.ndarray,
    base_expected_by_cell: np.ndarray,
) -> np.ndarray:
    """Re-anchor expected counts to actuals (opt-in sanity basis).

    Positive-base cells are scaled by total_actual / total_base so overall A/E
    is exactly 1; zero-base cells that nonetheless carry actual claims take the
    actual value as-is. This collapses A/E toward 1 by definition — use only
    for regression checks, never as an investigation basis.
    """
    out = np.zeros_like(base_expected_by_cell)
    mask = base_expected_by_cell > 0
    total_base_pos = float(base_expected_by_cell[mask].sum()) if mask.any() else 0.0
    zero_with_actual = ~mask & (actual_by_cell > 0)
    residual = float(actual_by_cell[zero_with_actual].sum()) if zero_with_actual.any() else 0.0
    if total_base_pos <= 0:
        out[zero_with_actual] = actual_by_cell[zero_with_actual]
        return out
    # Positive-base cells absorb the remaining mass so totals match exactly.
    scale = max(float(actual_by_cell.sum()) - residual, 0.0) / total_base_pos
    out[mask] = base_expected_by_cell[mask] * scale
    out[zero_with_actual] = actual_by_cell[zero_with_actual]
    return out
