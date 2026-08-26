"""Rate mathematics: base tables + deterministic control composition.

The *base* rate is a static age/gender/occupation curve from ``constants``.
All temporal behaviour comes from the date-bounded controls in ``Assumptions``:

    multiplier(d) = 1 + (drift_factor - 1) + sum(shock factors - 1)

Volatility noise multiplies this and is drawn once per (benefit, year).
The benchmark/expected basis uses base rates only (no controls), so at the
baseline A/E ~= 1 by construction while controls produce observable deviations.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from experience.assumptions.model import Assumptions
from experience.assumptions.resolve import drift_factor, shock_excess, volatility_sigma
from experience.domain.enums import BenefitType
from experience.rates.incidence_model import IncidenceModel
from experience.simulation.grid import build_grid


def deterministic_multiplier(assumptions: Assumptions, benefit: BenefitType, d: date) -> float:
    """Drift + shock multiplier at a single date (no noise)."""
    return (
        1.0
        + (drift_factor(assumptions.drift, benefit, d) - 1.0)
        + shock_excess(assumptions.shocks, benefit, d)
    )


def deterministic_multiplier_array(
    assumptions: Assumptions, benefit: BenefitType, dates: np.ndarray
) -> np.ndarray:
    """Vectorised drift + shock multiplier for an array of ``datetime64[D]``.

    Drift: the latest-defined covering segment wins (later list entries
    overwrite earlier ones). Shocks: additive excess over all covering
    segments naming this benefit.
    """
    out = np.ones(dates.shape, dtype=np.float64)
    py_dates = [date.fromisoformat(str(d)) for d in dates.astype("datetime64[D]").astype(object)]

    # Drift applies only inside each segment's window; later segments win on
    # overlap (latest-defined wins). Dates outside all windows keep factor 1.0.
    for seg in assumptions.drift:
        if seg.benefit is not None and seg.benefit != benefit:
            continue
        mask = np.array([seg.covers(d) for d in py_dates])
        if not mask.any():
            continue
        years = np.array([(d - seg.start_date).days / 365.25 for d in py_dates], dtype=np.float64)
        factor = 1.0 + seg.slope_per_year * years
        out = np.where(mask, factor, out)

    for shock_seg in assumptions.shocks:
        mask = np.array([shock_seg.covers(d) for d in py_dates])
        if not mask.any():
            continue
        shock_factor = shock_seg.factors.get(benefit)
        if shock_factor is None:
            continue
        out[mask] += shock_factor - 1.0
    return out


def build_noise_factors(
    assumptions: Assumptions, years: list[int], rng: np.random.Generator
) -> dict[BenefitType, dict[int, float]]:
    """Per-(benefit, year) volatility noise factors; drawn in fixed order.

    Benefits/years with sigma == 0 consume no RNG draws, so a neutral
    configuration reproduces the baseline stream exactly (no-op property).
    """
    result: dict[BenefitType, dict[int, float]] = {}
    for benefit in BenefitType:
        per_year: dict[int, float] = {}
        for year in years:
            sigma = volatility_sigma(assumptions.volatility, benefit, date(year, 6, 30))
            if sigma > 0.0:
                per_year[year] = float(rng.normal(1.0, sigma))
            else:
                per_year[year] = 1.0
        result[benefit] = per_year
    return result


def base_cell_expectations(
    benefit: BenefitType,
    exposure: pd.DataFrame,
    assumptions: Assumptions,
    model: IncidenceModel,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Base expected claim counts per eligible policy-year cell (no controls).

    Args:
        benefit: the benefit line.
        exposure: unified exposure DataFrame.
        assumptions: study window source.
        model: which rate layer to use — Layer A for actual generation,
            Layer B for the expected basis.

    Returns:
        lambda_det: 1-D array of base expected claims per eligible cell.
        cell_policy: policy index for each cell.
        cell_year: study-year index for each cell.
    """
    grid = build_grid(exposure, benefit, assumptions)
    n_years = grid.n_years

    has_benefit = exposure[f"has_{benefit.value.lower()}"].to_numpy()[:, None]
    eligible = grid.in_force() & has_benefit
    cell_policy, cell_year = np.where(eligible)

    ages_at_year = grid.ages_at_year().astype(np.float64)[eligible]

    base = model.age_rate_array(benefit, ages_at_year) / 1000.0
    eligible_flat = eligible.ravel()
    policy_idx_all = np.repeat(np.arange(len(grid.genders)), n_years)
    gf = model.gender_factor(benefit, grid.genders)[policy_idx_all][eligible_flat]
    om = model.occupation_multiplier(benefit, grid.occs)[
        np.repeat(np.arange(len(grid.occs)), n_years)
    ][eligible_flat]
    in_force_years = (grid.overlap_days[eligible] / 365.25).astype(np.float64)

    return base * gf * om * in_force_years, cell_policy, cell_year
