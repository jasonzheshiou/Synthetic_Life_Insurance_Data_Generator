"""Unified policy-exposure generation (one generator entry for all benefits).

Vectorised re-architecture of the original ``generate_unified_exposure``; all
selection weights and distributions are imported from ``domain.constants``.
Deterministic: a fresh ``np.random.Generator`` is created by the caller from
``assumptions.seed`` — no global RNG state is touched.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from experience.assumptions.model import Assumptions
from experience.domain.constants import (
    BENEFIT_ATTACHMENT,
    CHANNEL_WEIGHTS,
    GENDER_WEIGHTS,
    INSIDE_SUPER_PROB,
    IP_BENEFIT_FACTOR,
    IP_INCOME_BOUNDS,
    IP_INCOME_LOGNORMAL,
    ISSUE_EPOCH,
    PREMIUM_TYPE_STEPPED_PROB,
    SMOKER_STATUSES,
    SMOKER_WEIGHTS,
    STATE_WEIGHTS,
    STATES,
    SUM_INSURED_PARAMS,
    SUM_INSURED_PARAMS_WHITE_COLLAR,
)
from experience.domain.enums import BenefitType
from experience.domain.errors import SimulationError
from experience.domain.ids import make_policy_id
from experience.rates.lapse import simulate_lapse


def _lapse_col(arr: np.ndarray) -> np.ndarray:
    """Convert a datetime64 lapse array (with NaT) to an object array of date|None."""
    ts = pd.Series(pd.to_datetime(arr))
    dates = ts.dt.date.where(~ts.isna(), other=None)
    return dates.to_numpy()


def generate_exposure(assumptions: Assumptions, rng: np.random.Generator) -> pd.DataFrame:
    """Generate the unified exposure dataset for one pipeline run.

    Args:
        assumptions: typed configuration (n_policies, study window).
        rng: caller-created numpy Generator (determinism contract).

    Returns:
        DataFrame with one row per policy; columns match ``ExposureRecord``.
    """
    n = assumptions.n_policies
    if n <= 0:
        raise SimulationError(f"n_policies must be > 0, got {n}")

    # --- demographics -----------------------------------------------------
    genders = rng.choice(list(GENDER_WEIGHTS), size=n, p=list(GENDER_WEIGHTS.values()))
    occ_specs = assumptions.base_rates.occupation_classes
    occ_classes = rng.choice(
        list(occ_specs), size=n, p=[spec.weight for spec in occ_specs.values()]
    )
    smokers = rng.choice(SMOKER_STATUSES, size=n, p=list(SMOKER_WEIGHTS.values()))
    states = rng.choice(STATES, size=n, p=list(STATE_WEIGHTS.values()))
    channels = rng.choice(list(CHANNEL_WEIGHTS), size=n, p=list(CHANNEL_WEIGHTS.values()))

    # --- policy dates -----------------------------------------------------
    span_days = (assumptions.study_end - ISSUE_EPOCH).days
    issue_offsets = rng.integers(0, span_days + 1, size=n)
    issue_dates = pd.to_datetime(ISSUE_EPOCH) + pd.to_timedelta(issue_offsets, unit="D")

    # Entry age: randint(18, max_entry_age+1);
    # max_entry_age = max(65 - (study_end.year - issue.year), 18)
    issue_years = np.asarray(issue_dates.year)
    max_entry = np.maximum(65 - (assumptions.study_end.year - issue_years), 18)
    entry_ages = rng.integers(18, max_entry + 1, size=n)

    dob = issue_dates - pd.to_timedelta((entry_ages * 365.25).astype(int), unit="D")

    expiry_offsets = rng.integers(365, 18250 + 1, size=n)
    expiry_dates = issue_dates + pd.to_timedelta(expiry_offsets, unit="D")

    # --- lapse model (REMAINING-WORK §1) -------------------------------------
    # Runs after policy dates, before benefit attachment (fixed draw order).
    # ``lapse is None`` keeps the pre-lapse RNG stream exactly (regression
    # guard): neutral attributes, no draws, no lapse dates.
    if assumptions.lapse is not None:
        premium_types = np.where(rng.random(n) < PREMIUM_TYPE_STEPPED_PROB, "Stepped", "Level")
        inside_super = rng.random(n) < INSIDE_SUPER_PROB
        lapse_dates = simulate_lapse(
            issue_dates=issue_dates.to_numpy(),
            expiry_dates=expiry_dates.to_numpy(),
            dob=dob.to_numpy(),
            genders=genders,
            occupation_classes=occ_classes,
            smoker_statuses=smokers,
            channels=channels,
            premium_types=premium_types,
            inside_super=inside_super,
            study_start=np.datetime64(assumptions.study_start.isoformat()),
            study_end=np.datetime64(assumptions.study_end.isoformat()),
            model=assumptions.lapse,
            rng=rng,
        )
    else:
        premium_types = np.full(n, "Stepped")
        inside_super = np.zeros(n, dtype=bool)
        lapse_dates = {b: np.full(n, "NaT", dtype="datetime64[D]") for b in BenefitType}

    # --- benefit attachment & sums insured ---------------------------------
    white_collar = np.isin(occ_classes, ["Professional", "White Collar"])
    has_flags: dict[BenefitType, np.ndarray] = {}
    for benefit in BenefitType:
        has_flags[benefit] = rng.random(n) < BENEFIT_ATTACHMENT[benefit]

    # A benefit the policy does not carry cannot lapse.
    for benefit in BenefitType:
        mask = ~has_flags[benefit]
        if mask.any():
            lapse_dates[benefit][mask] = np.datetime64("NaT", "D")

    def _si(benefit: BenefitType) -> np.ndarray:
        params_wc = SUM_INSURED_PARAMS_WHITE_COLLAR[benefit]
        params_mc = SUM_INSURED_PARAMS[benefit]
        si = np.empty(n, dtype=np.float64)
        for wc, (params, lo, hi) in ((True, params_wc), (False, params_mc)):
            mask = white_collar if wc else ~white_collar
            if not mask.any():
                continue
            mean, sigma = params
            si[mask] = np.clip(rng.lognormal(mean, sigma, size=int(mask.sum())), lo, hi)
        return si

    death_si = _si(BenefitType.DEATH)
    ci_si = _si(BenefitType.CI)
    tpd_si = _si(BenefitType.TPD)

    income_mean, income_sigma = IP_INCOME_LOGNORMAL
    lo, hi = IP_INCOME_BOUNDS
    monthly_income = np.clip(rng.lognormal(income_mean, income_sigma, size=n), lo, hi)
    ip_benefit = (monthly_income * IP_BENEFIT_FACTOR).astype(int)

    # --- assemble ----------------------------------------------------------
    df = pd.DataFrame(
        {
            "policy_id": [make_policy_id(i + 1) for i in range(n)],
            "date_of_birth": np.asarray(dob.date),
            "gender": genders,
            "occupation_class": occ_classes,
            "smoker_status": smokers,
            "state": states,
            "distribution_channel": channels,
            "death_sum_insured": np.where(has_flags[BenefitType.DEATH], death_si, 0.0),
            "ci_sum_insured": np.where(has_flags[BenefitType.CI], ci_si, 0.0),
            "tpd_sum_insured": np.where(has_flags[BenefitType.TPD], tpd_si, 0.0),
            "ip_monthly_benefit": np.where(has_flags[BenefitType.IP], ip_benefit, 0).astype(float),
            "has_death": has_flags[BenefitType.DEATH],
            "has_ci": has_flags[BenefitType.CI],
            "has_tpd": has_flags[BenefitType.TPD],
            "has_ip": has_flags[BenefitType.IP],
            "policy_issue_date": np.asarray(issue_dates.date),
            "policy_expiry_date": np.asarray(expiry_dates.date),
            "premium_type": premium_types,
            "inside_super": inside_super,
            "death_lapse_date": _lapse_col(lapse_dates[BenefitType.DEATH]),
            "ci_lapse_date": _lapse_col(lapse_dates[BenefitType.CI]),
            "tpd_lapse_date": _lapse_col(lapse_dates[BenefitType.TPD]),
            "ip_lapse_date": _lapse_col(lapse_dates[BenefitType.IP]),
        }
    )
    return df
