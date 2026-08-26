"""Rate-layer separation tests: Layer A (base actuals) vs Layer B (actuarial)."""

from __future__ import annotations

from datetime import date

import pytest

from conftest import ae_tolerance
from experience.analysis.ae import overall_ae
from experience.analysis.termination import overall_termination_ae
from experience.application.orchestrator import run_pipeline
from experience.assumptions.controls import DriftSegment, ShockSegment, VolatilitySegment
from experience.assumptions.model import Assumptions
from experience.domain.enums import BenefitType, DiagnosisCategory
from experience.rates import (
    DEFAULT_ACTUARIAL_ASSUMPTIONS,
    DEFAULT_BASE_RATES,
    actuarial_from_base,
    load_actuarial_assumptions,
    load_base_rates,
    save_actuarial_assumptions,
    save_base_rates,
    sync_actuarial_to_base,
)


def test_default_layers_identical() -> None:
    # By default the actuarial assumption equals the base actual rates, so
    # baseline A/E ~= 1.0 by construction.
    assert actuarial_from_base(DEFAULT_BASE_RATES) == DEFAULT_ACTUARIAL_ASSUMPTIONS


def test_yaml_round_trip(tmp_path) -> None:
    p_base = tmp_path / "base.yaml"
    p_act = tmp_path / "actuarial.yaml"
    save_base_rates(DEFAULT_BASE_RATES, p_base)
    save_actuarial_assumptions(DEFAULT_ACTUARIAL_ASSUMPTIONS, p_act)
    assert load_base_rates(p_base) == DEFAULT_BASE_RATES
    assert load_actuarial_assumptions(p_act) == DEFAULT_ACTUARIAL_ASSUMPTIONS


def test_sync_actuarial_to_base(small_assumptions: Assumptions) -> None:
    # Tweak a base rate, sync, and check the actuarial layer follows.
    tweaked = small_assumptions.model_copy(
        update={
            "base_rates": small_assumptions.base_rates.model_copy(
                update={
                    "incidence_age_tables": {
                        **small_assumptions.base_rates.incidence_age_tables,
                        BenefitType.DEATH: {
                            **small_assumptions.base_rates.incidence_age_tables[BenefitType.DEATH],
                            40: 0.90,
                        },
                    }
                }
            )
        }
    )
    synced = sync_actuarial_to_base(tweaked)
    assert synced.actuarial_assumptions.expected_incidence_age_tables[BenefitType.DEATH][40] == 0.90
    # sync only touches the actuarial block
    assert synced.base_rates == tweaked.base_rates
    assert synced.seed == tweaked.seed
    assert synced.targets == tweaked.targets


def test_tweak_actuarial_only_moves_expected(small_assumptions: Assumptions) -> None:
    """Layer B tweaks must never touch generated actuals (bit-identical)."""
    # Double the assumed MH recovery curve (expected termination rises).
    actuarial = small_assumptions.actuarial_assumptions.model_copy(
        update={
            "assumed_recovery_curves": {
                **small_assumptions.actuarial_assumptions.assumed_recovery_curves,
                BenefitType.IP: {
                    **small_assumptions.actuarial_assumptions.assumed_recovery_curves[
                        BenefitType.IP
                    ],
                    DiagnosisCategory.MENTAL_HEALTH: [
                        2.0 * r
                        for r in small_assumptions.actuarial_assumptions.assumed_recovery_curves[
                            BenefitType.IP
                        ][DiagnosisCategory.MENTAL_HEALTH]
                    ],
                },
            }
        }
    )
    tweaked = small_assumptions.model_copy(update={"actuarial_assumptions": actuarial})

    base = run_pipeline(small_assumptions)
    ctrl = run_pipeline(tweaked)

    # Actuals are generated from Layer A only -> bit-identical claims.
    for benefit in BenefitType:
        assert base.store.claims(benefit).equals(ctrl.store.claims(benefit)), (
            f"{benefit.value} claims changed when only the actuarial layer was tweaked"
        )
    # But the MH termination A/E moves: observed unchanged, assumed doubled -> ~0.5.
    term = ctrl.termination_ae[BenefitType.IP]
    mh = term[term["Diagnosis"] == DiagnosisCategory.MENTAL_HEALTH.value]
    assert overall_termination_ae(mh) == pytest.approx(0.5, abs=0.15)


def test_tweak_base_rates_only_moves_actuals(small_assumptions: Assumptions) -> None:
    """Layer A tweaks change actuals; expected (Layer B) is untouched."""
    base_rates = small_assumptions.base_rates.model_copy(
        update={
            "incidence_age_tables": {
                **small_assumptions.base_rates.incidence_age_tables,
                BenefitType.IP: {
                    **small_assumptions.base_rates.incidence_age_tables[BenefitType.IP],
                    30: 45.0,  # tripled IP incidence at age 30
                },
            }
        }
    )
    tweaked = small_assumptions.model_copy(update={"base_rates": base_rates})

    base = run_pipeline(small_assumptions)
    ctrl = run_pipeline(tweaked)

    ip_base = base.store.claims(BenefitType.IP)
    ip_ctrl = ctrl.store.claims(BenefitType.IP)
    assert not ip_base.equals(ip_ctrl), "base-rates tweak had no effect on actuals"
    # More mass at younger ages with the tripled age-30 rate
    mean_age_base = float(ip_base["attained_age_at_onset"].mean())
    mean_age_ctrl = float(ip_ctrl["attained_age_at_onset"].mean())
    assert mean_age_ctrl < mean_age_base


def test_controls_never_touch_expected(small_assumptions: Assumptions) -> None:
    """Knobs (drift/shock/volatility) change ACTUALS only — the expected basis
    (Layer B applied to exposure) is bit-identical to the baseline run."""
    controlled = small_assumptions.model_copy(
        update={
            "drift": [
                DriftSegment(
                    benefit=BenefitType.CI,
                    start_date=date(2019, 1, 1),
                    end_date=date(2024, 12, 31),
                    slope_per_year=0.5,
                )
            ],
            "shocks": [
                ShockSegment(
                    name="covid",
                    start_date=date(2020, 1, 1),
                    end_date=date(2022, 12, 31),
                    factors={BenefitType.DEATH: 2.0},
                )
            ],
            "volatility": [
                VolatilitySegment(
                    benefit=BenefitType.IP,
                    start_date=date(2015, 1, 1),
                    end_date=date(2024, 12, 31),
                    sigma=0.3,
                )
            ],
        }
    )
    base = run_pipeline(small_assumptions)
    ctrl = run_pipeline(controlled)

    for benefit in BenefitType:
        b_exp = base.ae[benefit].set_index(["Age", "Gender", "Year"])["Expected"]
        c_exp = ctrl.ae[benefit].set_index(["Age", "Gender", "Year"])["Expected"]
        common = b_exp.index.intersection(c_exp.index)
        assert b_exp.loc[common].equals(c_exp.loc[common]), (
            f"{benefit.value}: controls changed a cell's expected count"
        )
        # Cells present in only one run are actual-only rows with zero expected
        # (row-set artifacts of the outer merge, never an expected change).
        assert (b_exp.loc[b_exp.index.difference(c_exp.index)] == 0).all()
        assert (c_exp.loc[c_exp.index.difference(b_exp.index)] == 0).all()
    # The shock on Death visibly moves Death actuals inside its window.
    base_death = base.ae[BenefitType.DEATH]
    ctrl_death = ctrl.ae[BenefitType.DEATH]
    assert not base_death["Actual"].equals(ctrl_death["Actual"])


def test_sync_restores_baseline_ae_after_base_tweak(small_assumptions: Assumptions) -> None:
    """If A/E is not ~1 (Layer B no longer matches Layer A), re-anchoring Layer B
    to Layer A once (sync) brings A/E back to ~1 without touching actuals.

    Calibration is switched off first so the Layer A tweak is visible in the
    overall A/E (with ``calibrate_to_target`` the totals are normalised to 1
    by construction).
    """
    tweaked = small_assumptions.model_copy(
        update={
            "base_rates": small_assumptions.base_rates.model_copy(
                update={
                    "incidence_age_tables": {
                        **small_assumptions.base_rates.incidence_age_tables,
                        BenefitType.DEATH: {
                            **small_assumptions.base_rates.incidence_age_tables[BenefitType.DEATH],
                            40: 0.90,  # higher death rate at age 40
                        },
                    }
                }
            ),
            "actuarial_assumptions": small_assumptions.actuarial_assumptions.model_copy(
                update={"calibrate_to_target": False}
            ),
        }
    )
    drifted = run_pipeline(tweaked)
    # Uncalibrated Layer B (original rates) no longer matches the tweaked
    # Layer A, so overall A/E sits far from 1 — well beyond the noise band.
    assert overall_ae(drifted.ae[BenefitType.DEATH]) != pytest.approx(1.0, abs=0.5)

    synced = sync_actuarial_to_base(tweaked)
    restored = run_pipeline(synced)
    tol = ae_tolerance(tweaked.targets[BenefitType.DEATH])
    assert overall_ae(restored.ae[BenefitType.DEATH]) == pytest.approx(1.0, abs=tol)
    # Actuals are generated from Layer A only -> identical to the drifted run.
    assert restored.store.claims(BenefitType.DEATH).equals(drifted.store.claims(BenefitType.DEATH))
