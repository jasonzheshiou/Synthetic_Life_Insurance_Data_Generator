"""Benchmark construction (the expected basis for A/E).

Benchmarks use base rate tables only — no user controls — so that at the
baseline (no controls) generated claims and expectations are proportional to
the same weights and A/E ~= 1 by construction. Controls shift actuals relative
to this fixed expectation inside their windows (HANDOVER.md §6c, §9a).

For each benefit a rate table is produced in the original layout: rows =
Age x Gender, columns = ``{prefix}_{year}`` plus a mean column. Rates are per
1,000 person-years and scaled so that total expected claims equal the target.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from experience.assumptions.model import Assumptions
from experience.domain.constants import BENCHMARK_AGE_MAX, BENCHMARK_AGE_MIN
from experience.domain.enums import BenefitType
from experience.domain.errors import SimulationError
from experience.domain.registry import get_descriptor
from experience.simulation.grid import build_grid
from experience.simulation.rates import base_cell_expectations

#: Per-benefit per-cell expected counts: (exp_cell, cell_policy, cell_year).
ExpectedCells = dict[BenefitType, tuple[np.ndarray, np.ndarray, np.ndarray]]


def build_benchmarks(
    exposure: pd.DataFrame,
    assumptions: Assumptions,
    expected_cells: ExpectedCells | None = None,
) -> dict[BenefitType, pd.DataFrame]:
    """Build benchmark rate tables for all four benefits.

    ``expected_cells`` (from :func:`expected_counts`) may be passed in to reuse
    the per-cell expected basis computed once by the caller (e.g. the
    orchestrator) instead of recomputing it here.
    """
    return {b: _build_one(b, exposure, assumptions, expected_cells) for b in BenefitType}


def expected_counts(
    benefit: BenefitType, exposure: pd.DataFrame, assumptions: Assumptions
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Expected claim counts per eligible cell (Layer B actuarial basis).

    Uses the actuarial assumption layer's incidence tables — never the base
    generation rates or user knobs. When ``calibrate_to_target`` is set (the
    default) counts are scaled so their total equals the claim target, keeping
    baseline A/E ~= 1 by construction.

    Returns:
        exp_cell: 1-D array of expected claims per eligible cell.
        cell_policy: policy index for each cell.
        cell_year: study-year index for each cell.
    """
    actuarial = assumptions.actuarial_assumptions
    lambda_det, cell_policy, cell_year = base_cell_expectations(
        benefit, exposure, assumptions, actuarial.incidence_model
    )
    if len(lambda_det) == 0:
        raise SimulationError(f"No eligible exposure for {benefit.value}")
    total = lambda_det.sum()
    if not np.isfinite(total) or total <= 0:
        raise SimulationError("Degenerate expected counts")
    if not actuarial.calibrate_to_target:
        return lambda_det, cell_policy, cell_year
    scale = float(assumptions.targets[benefit]) / total
    return lambda_det * scale, cell_policy, cell_year


def _build_one(
    benefit: BenefitType,
    exposure: pd.DataFrame,
    assumptions: Assumptions,
    expected_cells: ExpectedCells | None = None,
) -> pd.DataFrame:
    descriptor = get_descriptor(benefit)
    prefix = descriptor.benchmark_prefix
    years = list(range(assumptions.study_start.year, assumptions.study_end.year + 1))

    if expected_cells is not None and benefit in expected_cells:
        exp_cell, cell_policy, cell_year = expected_cells[benefit]
    else:
        exp_cell, cell_policy, cell_year = expected_counts(benefit, exposure, assumptions)

    grid = build_grid(exposure, benefit, assumptions)
    n_years = grid.n_years
    ages_at_year = grid.ages_at_year()

    # person-years per (policy, year), zero where not in force
    in_force_years_grid = np.where(grid.in_force(), grid.overlap_days / 365.25, 0.0)

    # --- vectorised aggregation over the full policy-year grid -------------
    n_policies = len(exposure)
    flat_pos = cell_policy * n_years + cell_year
    exp_grid = np.zeros(n_policies * n_years)
    py_grid = np.zeros(n_policies * n_years)
    np.add.at(exp_grid, flat_pos, exp_cell)
    np.add.at(py_grid, flat_pos, in_force_years_grid[cell_policy, cell_year])

    policy_of_flat = np.arange(n_policies * n_years) // n_years
    year_of_flat = np.arange(n_policies * n_years) % n_years
    flat_ages = ages_at_year[policy_of_flat, year_of_flat]
    flat_genders = grid.genders[np.repeat(np.arange(n_policies), n_years)]

    # composite key: (age * 10 + gender_idx) * n_years + year_idx
    age_key_max = (BENCHMARK_AGE_MAX + 5) * 10
    flat_keys = flat_ages.astype(np.int64) * 10 + (flat_genders == "Female").astype(np.int64)
    composite = np.clip(flat_keys, 0, age_key_max - 1) * n_years + year_of_flat
    size = age_key_max * n_years
    exp_by_key = np.bincount(composite, weights=exp_grid, minlength=size)
    py_by_key = np.bincount(composite, weights=py_grid, minlength=size)

    bench_rows = []
    for age in range(BENCHMARK_AGE_MIN, BENCHMARK_AGE_MAX + 1):
        for gender in ("Male", "Female"):
            key_base = (age * 10 + (1 if gender == "Female" else 0)) * n_years
            row: dict[str, object] = {"Age": age, "Gender": gender}
            year_rates = []
            for y_i, year in enumerate(years):
                exp_val = float(exp_by_key[key_base + y_i])
                pyr = float(py_by_key[key_base + y_i])
                rate = (exp_val / pyr) * 1000.0 if pyr > 0 else 0.0
                row[f"{prefix}_{year}"] = round(rate, 4)
                year_rates.append(rate)
            row[prefix] = round(float(np.mean(year_rates)), 4)
            bench_rows.append(row)

    return pd.DataFrame(bench_rows)
