"""Simulation tests: determinism, no-op property, control sensitivity."""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

from experience.application.orchestrator import run_pipeline
from experience.assumptions.controls import DriftSegment, ShockSegment, VolatilitySegment
from experience.assumptions.model import Assumptions
from experience.domain.enums import BenefitType


def _run(a: Assumptions):
    return run_pipeline(a)


# ---------------------------------------------------------------------------
# Determinism (HANDOVER.md §7 seed rule)
# ---------------------------------------------------------------------------


def test_same_seed_identical_output(small_assumptions: Assumptions) -> None:
    r1 = _run(small_assumptions)
    r2 = _run(small_assumptions)
    pd.testing.assert_frame_equal(r1.store.exposure, r2.store.exposure)
    for benefit in BenefitType:
        pd.testing.assert_frame_equal(
            r1.store.claims(benefit), r2.store.claims(benefit), check_names=False
        )


def test_different_seed_changes_output(small_assumptions: Assumptions) -> None:
    a2 = small_assumptions.model_copy(update={"seed": 7})
    r1 = _run(small_assumptions)
    r2 = _run(a2)
    assert not r1.store.exposure["gender"].equals(r2.store.exposure["gender"])


# ---------------------------------------------------------------------------
# No-op property: neutral controls reproduce the baseline exactly (same seed)
# ---------------------------------------------------------------------------


def test_neutral_controls_are_exact_no_op(small_assumptions: Assumptions) -> None:
    neutral = small_assumptions.model_copy(
        update={
            "drift": [
                DriftSegment(
                    start_date=date(2015, 1, 1), end_date=date(2024, 12, 31), slope_per_year=0.0
                )
            ],
            "shocks": [
                ShockSegment(
                    name="none",
                    start_date=date(2015, 1, 1),
                    end_date=date(2024, 12, 31),
                    factors=dict.fromkeys(BenefitType, 1.0),
                )
            ],
            "volatility": [
                VolatilitySegment(
                    start_date=date(2015, 1, 1), end_date=date(2024, 12, 31), sigma=0.0
                )
            ],
        }
    )
    r_base = _run(small_assumptions)
    r_neutral = _run(neutral)
    for benefit in BenefitType:
        pd.testing.assert_frame_equal(
            r_base.store.claims(benefit), r_neutral.store.claims(benefit), check_names=False
        )


# ---------------------------------------------------------------------------
# Control sensitivity (HANDOVER.md §9a): each control has an observable effect
# ---------------------------------------------------------------------------


def test_shock_spikes_death_in_window_only(small_assumptions: Assumptions) -> None:
    shocked = small_assumptions.model_copy(
        update={
            "shocks": [
                ShockSegment(
                    name="covid",
                    start_date=date(2020, 1, 1),
                    end_date=date(2022, 12, 31),
                    factors={BenefitType.DEATH: 2.0},
                )
            ]
        }
    )
    r_base = _run(small_assumptions)
    r_shock = _run(shocked)

    def by_year(frame: pd.DataFrame) -> pd.Series:
        return pd.to_datetime(frame["claim_onset_date"]).dt.year.value_counts().sort_index()

    base_y, shock_y = by_year(r_base.store.death_claims), by_year(r_shock.store.death_claims)
    in_window = list(range(2020, 2023))
    out_window = [y for y in range(2015, 2025) if y not in (2020, 2021, 2022)]

    # visible spike inside the window...
    assert sum(shock_y.get(y, 0) for y in in_window) > sum(base_y.get(y, 0) for y in in_window)
    # ...and no spike outside it. A *decrease* outside the window is
    # expected: with a fixed claim target the shock pulls mass into the
    # window, and lapse trims late-year exposure further.
    base_out = sum(base_y.get(y, 0) for y in out_window)
    shock_out = sum(shock_y.get(y, 0) for y in out_window)
    assert shock_out <= base_out + max(3.0, 0.25 * base_out)
    # ...and A/E above 1 exactly there (expected basis is control-free)
    ae = r_shock.ae[BenefitType.DEATH]
    window_ae = ae[ae["Year"].isin(in_window)]
    assert float(window_ae["Actual"].sum() / window_ae["Expected"].sum()) > 1.05


def test_drift_shifts_ci_trend_in_window(small_assumptions: Assumptions) -> None:
    drifted = small_assumptions.model_copy(
        update={
            "drift": [
                DriftSegment(
                    benefit=BenefitType.CI,
                    start_date=date(2019, 1, 1),
                    end_date=date(2024, 12, 31),
                    slope_per_year=0.50,
                )
            ]
        }
    )
    r_drift = _run(drifted)

    ae = r_drift.ae[BenefitType.CI]
    window = ae[(ae["Year"] >= 2019)]
    outside = ae[(ae["Year"] < 2019)]
    # Drift pulls actuals INTO the window: the actual share of the window
    # exceeds the control-free expected share. Comparing shares (not A/E)
    # keeps the check robust to the Poisson total noise at small test scale.
    total = float(ae["Actual"].sum())
    expected_total = float(ae["Expected"].sum())
    assert window["Actual"].sum() / total > window["Expected"].sum() / expected_total
    assert outside["Actual"].sum() / total < outside["Expected"].sum() / expected_total
    # ...and, with a fixed claim target, shifts mass out of the rest of the period
    assert float(outside["Actual"].sum() / outside["Expected"].sum()) < 0.95

    # sub-window property: the multiplier is exactly neutral outside the window
    from experience.simulation.rates import deterministic_multiplier_array

    mid = np.array([np.datetime64(f"{y}-07-01") for y in range(2015, 2019)])
    mults = deterministic_multiplier_array(drifted, BenefitType.CI, mid)
    assert np.all(mults == 1.0)


def test_volatility_increases_year_variance_not_mean(small_assumptions: Assumptions) -> None:
    noisy = small_assumptions.model_copy(
        update={
            "volatility": [
                VolatilitySegment(
                    benefit=BenefitType.IP,
                    start_date=date(2015, 1, 1),
                    end_date=date(2024, 12, 31),
                    sigma=0.35,
                )
            ]
        }
    )

    def yearly_counts(a: Assumptions, seed_offset: int = 0) -> list[float]:
        a_s = a.model_copy(update={"seed": a.seed + seed_offset})
        r = _run(a_s)
        counts = (
            pd.to_datetime(r.store.ip_claims["claim_onset_date"])
            .dt.year.value_counts()
            .sort_index()
            .reindex(range(2015, 2025), fill_value=0)
            .to_numpy(dtype=float)
        )
        return counts

    base_runs = [yearly_counts(small_assumptions, i) for i in range(4)]
    noisy_runs = [yearly_counts(noisy, i) for i in range(4)]

    def cv(runs: list[list[float]]) -> float:
        stacked = np.array(runs)  # (runs, years)
        return float(stacked.std(axis=0).mean() / max(stacked.mean(axis=0).mean(), 1e-9))

    assert cv(noisy_runs) > cv(base_runs) * 1.5
    # mean level unchanged within Poisson sampling noise: per-run yearly mean
    # carries ~sqrt(target)/10 noise, so allow a 3-sigma band on the difference.
    target = small_assumptions.targets[BenefitType.IP]
    mean_diff = abs(np.array(noisy_runs).mean() - np.array(base_runs).mean())
    assert mean_diff < 3 * math.sqrt(target) / 10


def test_ip_recovery_multiplier_shortens_durations(small_assumptions: Assumptions) -> None:
    from experience.assumptions.controls import RecoverySegment

    fast = small_assumptions.model_copy(
        update={
            "ip_recovery": [
                RecoverySegment(
                    start_date=date(2022, 1, 1),
                    end_date=date(2024, 12, 31),
                    factors={"Mental Health": 3.0},
                )
            ]
        }
    )
    r_base = _run(small_assumptions)
    r_fast = _run(fast)

    def mh_durations(frame: pd.DataFrame) -> np.ndarray:
        sub = frame[
            (frame["primary_diagnosis_category"] == "Mental Health")
            & (pd.to_datetime(frame["claim_onset_date"]).dt.year >= 2022)
        ]
        return sub["claim_duration_months"].to_numpy(dtype=float)

    base_d, fast_d = mh_durations(r_base.store.ip_claims), mh_durations(r_fast.store.ip_claims)
    assert len(base_d) > 5
    assert len(fast_d) > 5
    assert float(np.mean(fast_d)) < float(np.mean(base_d)) * 0.8
