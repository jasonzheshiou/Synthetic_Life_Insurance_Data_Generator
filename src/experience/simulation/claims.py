"""Claim generation for all four benefit lines.

Design (A/E ~= 1 by construction, HANDOVER.md §6c/§9a):

- For each benefit, every in-force policy-year cell carries a base expected
  count ``lambda_det`` from the static rate tables (no controls).
- Generation draws a **Poisson total** ``~ Poisson(targets[benefit])`` — the
  natural sampling noise of a real experience study — then samples that many
  cells with replacement, probability proportional to
  ``lambda_noise = lambda_det * multiplier``, where ``multiplier`` includes
  drift + shocks + per-year volatility noise.
- The expected basis used for A/E is ``target * lambda_det / sum(lambda_det)``
  (base tables only). At the baseline (no controls) generation and expected
  are proportional to the same weights, so A/E ~= 1 within Poisson noise
  (~1/sqrt(target)); any control shifts actuals relative to that fixed
  expectation inside its window.

IP claims additionally simulate month-by-month termination (recovery/return to
work) using the recovery rate curves, scaled by the IP recovery control. Death,
CI and TPD are single-event benefits: they carry no termination/recovery model
(TPD is permanent by definition).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from experience.assumptions.model import Assumptions
from experience.assumptions.resolve import recovery_multiplier
from experience.domain.constants import (
    BENEFIT_PERIODS_IP,
    BENEFIT_PERIODS_TPD,
    CLAIM_OUTCOMES,
    DECLINE_REASONS_DEATH_CI,
    DECLINE_REASONS_TPD_IP,
    MAX_CLAIM_DURATION_MONTHS,
    TERMINATION_REASONS_IP,
    TPD_DEFINITIONS,
    WAITING_PERIODS_IP,
    WAITING_PERIODS_TPD,
)
from experience.domain.enums import BenefitType, ClaimOutcome, DiagnosisCategory
from experience.domain.errors import SimulationError
from experience.domain.ids import make_claim_id
from experience.rates.base_rates import BaseRates
from experience.simulation.grid import build_grid
from experience.simulation.rates import (
    base_cell_expectations,
    build_noise_factors,
    deterministic_multiplier_array,
)


def generate_claims(
    benefit: BenefitType, exposure: pd.DataFrame, assumptions: Assumptions, rng: np.random.Generator
) -> pd.DataFrame:
    """Generate claims for one benefit line.

    Args:
        benefit: the benefit line to simulate.
        exposure: unified exposure DataFrame (from ``generate_exposure``).
        assumptions: typed configuration (targets, controls, study window).
        rng: caller-created numpy Generator (determinism contract).

    Returns:
        DataFrame matching the benefit's claim schema; empty if target is 0.
    """
    target = int(assumptions.targets[benefit])
    if target <= 0:
        return _empty_claims(benefit)

    # --- base expected counts per eligible policy-year cell -----------------
    lambda_det, cell_policy, cell_year = base_cell_expectations(
        benefit, exposure, assumptions, assumptions.base_rates.incidence_model
    )
    if len(lambda_det) == 0:
        raise SimulationError(f"No eligible exposure for {benefit.value}")

    grid = build_grid(exposure, benefit, assumptions)
    # Benefit-level effective expiry: lapse trims the in-force window so the
    # actual side shares exactly the exposure the expected side reads.
    issue, expiry = grid.issue, grid.expiry
    dob = grid.dob
    genders, occs = grid.genders, grid.occs
    year_starts, year_ends = grid.year_starts, grid.year_ends
    years = list(range(assumptions.study_start.year, assumptions.study_end.year + 1))

    # --- controlled weights for generation ---------------------------------
    mid_year_dates = np.array([np.datetime64(f"{y}-07-01") for y in years])
    mult_by_year = deterministic_multiplier_array(assumptions, benefit, mid_year_dates)
    noise_by_year = build_noise_factors(assumptions, years, rng)[benefit]

    noise_cell = np.array([noise_by_year[years[y]] for y in cell_year])
    mult_cell = mult_by_year[cell_year] * noise_cell
    if np.any(mult_cell <= 0):
        raise SimulationError(
            f"Controls produce a non-positive rate multiplier for {benefit.value}; "
            "reduce drift slope / shock factors or volatility sigma"
        )
    lambda_noise = lambda_det * mult_cell

    total = lambda_noise.sum()
    if not np.isfinite(total) or total <= 0:
        raise SimulationError(f"Degenerate claim weights for {benefit.value}")
    probs = lambda_noise / total

    # Poisson total: the baseline overall A/E carries natural sampling noise
    # (~1/sqrt(target)) instead of being pinned to exactly 1.0. One draw per
    # benefit, in fixed enum order (determinism contract).
    n_claims = int(rng.poisson(target))
    if n_claims <= 0:
        return _empty_claims(benefit)
    chosen = rng.choice(len(lambda_noise), size=n_claims, p=probs)

    pol_idx = cell_policy[chosen]
    yr_idx = cell_year[chosen]

    # --- onset dates within the in-force window of each chosen year --------
    u = rng.random(n_claims)
    win_start = np.maximum(issue[pol_idx], year_starts[yr_idx])
    win_end = np.minimum(expiry[pol_idx], year_ends[yr_idx])
    lo_days = (win_end - win_start).astype("timedelta64[D]").astype(np.int64)
    onset_offsets = (u * (lo_days + 1)).astype(np.int64)
    onsets = win_start + onset_offsets.astype("timedelta64[D]")

    attained_age = (
        (onsets - dob[pol_idx]).astype("timedelta64[D]").astype(np.int64) // 365
    ).astype(int)
    claim_genders = genders[pol_idx]
    claim_occs = occs[pol_idx]

    # --- outcomes -----------------------------------------------------------
    outcomes = _draw_outcomes(CLAIM_OUTCOMES[benefit], rng, n_claims)

    df = pd.DataFrame(
        {
            "claim_id": [make_claim_id(benefit, i + 1) for i in range(n_claims)],
            "policy_id": exposure["policy_id"].to_numpy()[pol_idx],
            "claim_onset_date": _to_dates(onsets),
            "attained_age_at_onset": attained_age,
            "gender": claim_genders,
            "occupation_class": claim_occs,
            "claim_outcome": outcomes,
        }
    )

    if benefit is BenefitType.DEATH:
        df["death_sum_insured"] = exposure["death_sum_insured"].to_numpy()[pol_idx]
        df["decline_reason"] = _decline_reasons(DECLINE_REASONS_DEATH_CI, outcomes, rng)
    elif benefit is BenefitType.CI:
        df["ci_sum_insured"] = exposure["ci_sum_insured"].to_numpy()[pol_idx]
        cats, specifics = _diagnoses(benefit, n_claims, assumptions.base_rates, rng)
        df["primary_diagnosis_category"] = cats
        df["specific_diagnosis"] = specifics
        df["decline_reason"] = _decline_reasons(DECLINE_REASONS_DEATH_CI, outcomes, rng)
    elif benefit is BenefitType.TPD:
        df["tpd_sum_insured"] = exposure["tpd_sum_insured"].to_numpy()[pol_idx]
        cats, specifics = _diagnoses(benefit, n_claims, assumptions.base_rates, rng)
        df["primary_diagnosis_category"] = cats
        df["specific_diagnosis"] = specifics
        df["decline_reason"] = _decline_reasons(DECLINE_REASONS_TPD_IP, outcomes, rng)
        df["tpd_waiting_period"] = rng.choice(WAITING_PERIODS_TPD, size=n_claims)
        df["tpd_benefit_period"] = rng.choice(BENEFIT_PERIODS_TPD, size=n_claims)
        df["tpd_definition"] = rng.choice(TPD_DEFINITIONS, size=n_claims)
    else:  # IP
        df["ip_monthly_benefit"] = exposure["ip_monthly_benefit"].to_numpy()[pol_idx]
        cats, specifics = _diagnoses(benefit, n_claims, assumptions.base_rates, rng)
        df["primary_diagnosis_category"] = cats
        df["specific_diagnosis"] = specifics
        df["decline_reason"] = _decline_reasons(DECLINE_REASONS_TPD_IP, outcomes, rng)
        df["ip_waiting_period"] = rng.choice(WAITING_PERIODS_IP, size=n_claims)
        df["ip_benefit_period"] = rng.choice(BENEFIT_PERIODS_IP, size=n_claims)
        _apply_termination(df, cats, onsets, assumptions, rng)

    return df


def _to_dates(dates_arr: np.ndarray) -> list[date]:
    """Convert a datetime64 array (any resolution) to Python date objects."""
    return [pd.Timestamp(d).date() for d in dates_arr]


def _empty_claims(benefit: BenefitType) -> pd.DataFrame:
    from experience.domain.registry import get_descriptor

    cols = list(get_descriptor(benefit).claim_schema.model_fields)
    return pd.DataFrame({c: [] for c in cols})


def _draw_outcomes(
    probs: dict[ClaimOutcome, float], rng: np.random.Generator, n: int
) -> np.ndarray:
    names = list(probs)
    cum = np.cumsum([probs[o] for o in names])
    u = rng.random(n)
    idx = np.searchsorted(cum, u)
    return np.array(names)[idx]


def _decline_reasons(
    reasons: list[str], outcomes: np.ndarray, rng: np.random.Generator
) -> np.ndarray:
    n = len(outcomes)
    out = np.full(n, None, dtype=object)
    declined = outcomes == ClaimOutcome.DECLINED.value
    if declined.any():
        out[declined] = rng.choice(reasons, size=int(declined.sum()))
    return out


def _diagnoses(
    benefit: BenefitType, n: int, base_rates: BaseRates, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray]:
    table = base_rates.diagnosis_mix[benefit]
    cats = list(table)
    weights = [spec.weight for spec in table.values()]
    chosen_cats = rng.choice(cats, size=n, p=weights)
    specifics = np.empty(n, dtype=object)
    for i, cat in enumerate(chosen_cats):
        options = base_rates.specific_diagnoses[cat]
        specifics[i] = rng.choice(options)
    return chosen_cats, specifics


def _apply_termination(
    df: pd.DataFrame,
    cats: np.ndarray,
    onsets: np.ndarray,
    assumptions: Assumptions,
    rng: np.random.Generator,
) -> None:
    """Month-by-month recovery simulation for IP claims (in place).

    Recovery = return to work. Each open claim-month draws a recovery from the
    diagnosis-specific base recovery curve (scaled by the ``ip_recovery`` knob
    for claims whose onset falls inside a segment window). Termination reasons
    are recovery / death / max-benefit / lapse / etc.; claims still open at study
    end carry their elapsed duration.
    """
    n = len(df)
    study_end_d = np.datetime64(assumptions.study_end.isoformat())
    max_months = MAX_CLAIM_DURATION_MONTHS

    recovery_table = assumptions.base_rates.base_recovery_curves[BenefitType.IP]
    recovered_label = "Recovery/Return to Work"
    max_benefit_label = next(r for r in TERMINATION_REASONS_IP if "Maximum" in r)

    onset_dates = _to_dates(onsets)
    u = rng.random((n, max_months))

    durations = np.zeros(n, dtype=np.int64)
    terminated = np.zeros(n, dtype=bool)
    reasons = np.full(n, None, dtype=object)

    for m in range(max_months):
        month_start = onsets + np.timedelta64(m * 30, "D")
        still_open = ~terminated & (month_start < study_end_d)
        if not still_open.any():
            break
        idxs = np.where(still_open)[0]

        rates = np.array(
            [
                recovery_table[DiagnosisCategory(cats[i])][
                    min(m, len(recovery_table[DiagnosisCategory(cats[i])]) - 1)
                ]
                for i in idxs
            ],
            dtype=np.float64,
        )
        rec_mult = np.array(
            [
                recovery_multiplier(
                    assumptions.ip_recovery, DiagnosisCategory(cats[i]), onset_dates[i]
                )
                for i in idxs
            ],
            dtype=np.float64,
        )
        rates *= rec_mult

        recovered = u[idxs, m] < np.clip(rates, 0.0, 1.0)
        if recovered.any():
            hit = idxs[recovered]
            terminated[hit] = True
            durations[hit] = m + 1
            reasons[hit] = recovered_label

    # Claims still open at the final month cap: terminate with max benefit.
    capped = ~terminated & (onsets + np.timedelta64((max_months - 1) * 30, "D") >= study_end_d)
    if capped.any():
        terminated[capped] = True
        durations[capped] = max_months
        reasons[capped] = max_benefit_label

    # Claims still open at study end: duration = months elapsed (capped).
    open_mask = ~terminated
    if open_mask.any():
        elapsed_days = (study_end_d - onsets[open_mask]).astype("timedelta64[D]").astype(np.int64)
        durations[open_mask] = np.clip((elapsed_days / 30.44).astype(int), 1, max_months)

    df["is_recovered"] = terminated & (reasons == recovered_label)
    recovered_flags = df["is_recovered"].to_numpy()
    recovery_dates = _to_dates(onsets + durations.astype("timedelta64[D]") * 30)
    df["recovery_date"] = [
        d if r else None for d, r in zip(recovery_dates, recovered_flags, strict=True)
    ]
    df["termination_reason"] = reasons
    df["claim_duration_months"] = durations.astype(float)
    # durations are already clipped to [1, max_months] above, so months paid
    # equals the final duration for both terminated and still-open claims.
    df["months_paid"] = durations.astype(int)
