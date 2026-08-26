"""A/E (actual over expected) computation by age, gender, and year."""

from __future__ import annotations

import numpy as np
import pandas as pd

from experience.analysis.expected import auto_calibrate
from experience.assumptions.model import Assumptions
from experience.domain.datastore import DataStore
from experience.domain.enums import BenefitType
from experience.domain.errors import AnalysisError
from experience.simulation.benchmarks import expected_counts
from experience.simulation.grid import build_grid

AE_COLUMNS = ["Age", "Gender", "Year", "Actual", "Expected", "AE"]

#: Per-benefit per-cell expected counts: (exp_cell, cell_policy, cell_year).
ExpectedCells = dict[BenefitType, tuple[np.ndarray, np.ndarray, np.ndarray]]


def compute_ae(
    store: DataStore,
    assumptions: Assumptions,
    expected_cells: ExpectedCells | None = None,
) -> dict[BenefitType, pd.DataFrame]:
    """Compute A/E tables for all benefits.

    Args:
        store: validated DataStore from one pipeline run.
        assumptions: the configuration used to build ``store``.
        expected_cells: optional precomputed per-cell expected counts (from
            ``simulation.benchmarks.expected_counts``, e.g. built once by the
            orchestrator for the benchmark tables). When given, the expected
            basis is reused instead of being recomputed here.

    Returns:
        Per-benefit DataFrame with columns Age/Gender/Year/Actual/Expected/AE.
        AE is NaN where Expected == 0 and Actual > 0 (uninsurable cell).
    """
    return {b: _compute_one(b, store, assumptions, expected_cells) for b in BenefitType}


def _compute_one(
    benefit: BenefitType,
    store: DataStore,
    assumptions: Assumptions,
    expected_cells: ExpectedCells | None = None,
) -> pd.DataFrame:
    claims = store.claims(benefit)

    # --- actual counts by (age, gender, year) ------------------------------
    if claims.empty:
        actual = pd.DataFrame({"Age": [], "Gender": [], "Year": [], "Actual": []})
    else:
        onset_year = pd.to_datetime(claims["claim_onset_date"]).dt.year
        actual = (
            pd.DataFrame(
                {
                    "Age": claims["attained_age_at_onset"].astype(int),
                    "Gender": claims["gender"],
                    "Year": onset_year,
                }
            )
            .groupby(["Age", "Gender", "Year"], as_index=False)
            .size()
            .rename(columns={"size": "Actual"})
        )

    # --- expected counts by (age, gender, year) ----------------------------
    if expected_cells is not None and benefit in expected_cells:
        exp_cell, cell_policy, cell_year = expected_cells[benefit]
    else:
        exp_cell, cell_policy, cell_year = expected_counts(benefit, store.exposure, assumptions)

    grid = build_grid(store.exposure, benefit, assumptions)
    ages_at_year = grid.ages_at_year()
    genders = grid.genders
    years = list(range(assumptions.study_start.year, assumptions.study_end.year + 1))

    exp_df = (
        pd.DataFrame(
            {
                "Age": ages_at_year[cell_policy, cell_year],
                "Gender": genders[cell_policy],
                "Year": [years[y] for y in cell_year],
                "Expected": exp_cell,
            }
        )
        .groupby(["Age", "Gender", "Year"], as_index=False)["Expected"]
        .sum()
    )

    merged = actual.merge(exp_df, on=["Age", "Gender", "Year"], how="outer").fillna(0)
    if assumptions.expected_basis == "auto_calibrate":
        # Re-anchor per-cell expectations to accepted claims (sanity basis only).
        # Sort first so the actual/expected arrays are positionally aligned.
        merged = merged.sort_values(["Age", "Gender", "Year"]).reset_index(drop=True)
        merged["Expected"] = auto_calibrate(
            benefit, merged["Actual"].to_numpy(), merged["Expected"].to_numpy()
        )

    expected = merged["Expected"].to_numpy()
    actual_vals = merged["Actual"].to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        ae = np.where(expected > 0, actual_vals / np.where(expected > 0, expected, 1.0), np.nan)

    out = pd.DataFrame(
        {
            "Age": merged["Age"].astype(int),
            "Gender": merged["Gender"],
            "Year": merged["Year"].astype(int),
            "Actual": actual_vals.astype(int),
            "Expected": expected,
            "AE": ae,
        }
    )
    return out[AE_COLUMNS]


def overall_ae(ae_table: pd.DataFrame) -> float:
    """Overall A/E (total actual over total expected); raises if no expectation."""
    total_expected = float(ae_table["Expected"].sum())
    if total_expected <= 0:
        raise AnalysisError("Cannot compute overall A/E with zero expected claims")
    return float(ae_table["Actual"].sum() / total_expected)
