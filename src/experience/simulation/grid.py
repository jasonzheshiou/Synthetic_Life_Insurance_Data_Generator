"""Shared policy-year grid used by the simulation and analysis layers.

Claims generation, base cell expectations (Layer A *and* Layer B), benchmark
tables, and A/E all need the same (policy x study-year) in-force structure.
Building it once per benefit in one place keeps the arithmetic identical
everywhere — which is what makes A/E ~= 1 by construction (both sides of the
ratio read the same benefit-level exposure).

This module is a pure function of ``exposure`` + ``assumptions``: no RNG, no
I/O, no controls. The date arithmetic mirrors the original generators verbatim
so a refactor never shifts the deterministic output.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from experience.assumptions.model import Assumptions
from experience.domain.enums import BenefitType
from experience.rates.lapse import effective_expiry


@dataclass(frozen=True)
class PolicyYearGrid:
    """Per-policy arrays plus the (policy x year) in-force overlap matrix.

    ``overlap_days[i, j]`` is the number of in-force days of policy ``i`` in
    study year ``j`` (1-based count, so an in-force day counts 1). A value <= 0
    means the policy is not in force during that year for this benefit.
    """

    issue: np.ndarray  # datetime64[D], len n_policies
    expiry: np.ndarray  # datetime64[D] (benefit-level, lapse-trimmed)
    dob: np.ndarray  # datetime64[D], len n_policies
    genders: np.ndarray  # object/str, len n_policies
    occs: np.ndarray  # object/str, len n_policies
    year_starts: np.ndarray  # datetime64[D], len n_years
    year_ends: np.ndarray  # datetime64[D], len n_years
    n_years: int
    overlap_days: np.ndarray  # (n_policies, n_years) int64

    def in_force(self) -> np.ndarray:
        """Boolean (n_policies, n_years) mask: policy in force that year."""
        return self.overlap_days > 0

    def ages_at_year(self) -> np.ndarray:
        """Attained age (int, floored) of each policy at each year start."""
        return (self.year_starts[None, :] - self.dob[:, None]).astype("timedelta64[D]").astype(
            np.int64
        ) // 365


def build_grid(
    exposure: pd.DataFrame, benefit: BenefitType, assumptions: Assumptions
) -> PolicyYearGrid:
    """Build the (policy x study-year) in-force grid for one benefit line.

    The expiry used is the benefit-level effective expiry
    (``min(policy_expiry_date, <benefit>_lapse_date)``), so the expected side
    reads exactly the exposure the actual side was generated from.
    """
    years = list(range(assumptions.study_start.year, assumptions.study_end.year + 1))
    n_years = len(years)

    issue = pd.to_datetime(exposure["policy_issue_date"]).to_numpy()
    expiry = effective_expiry(exposure, benefit)
    dob = pd.to_datetime(exposure["date_of_birth"]).to_numpy()
    genders = exposure["gender"].to_numpy()
    occs = exposure["occupation_class"].to_numpy()

    year_starts = np.array([np.datetime64(f"{y}-01-01") for y in years])
    year_ends = np.array([np.datetime64(f"{y}-12-31") for y in years])

    start = np.maximum(issue[:, None], year_starts[None, :])
    end = np.minimum(expiry[:, None], year_ends[None, :])
    overlap_days = (end - start).astype("timedelta64[D]").astype(np.int64) + 1

    return PolicyYearGrid(
        issue=issue,
        expiry=expiry,
        dob=dob,
        genders=genders,
        occs=occs,
        year_starts=year_starts,
        year_ends=year_ends,
        n_years=n_years,
        overlap_days=overlap_days,
    )
