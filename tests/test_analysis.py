"""Analysis tests: baseline A/E ~= 1 within Poisson noise, auto-calibrate basis."""

from __future__ import annotations

import numpy as np
import pytest

from conftest import ae_tolerance
from experience.analysis.ae import overall_ae
from experience.application.orchestrator import run_pipeline
from experience.assumptions.controls import ShockSegment
from experience.assumptions.model import Assumptions
from experience.domain.enums import BenefitType


def test_baseline_overall_ae_is_one(small_assumptions: Assumptions) -> None:
    result = run_pipeline(small_assumptions)
    for benefit in BenefitType:
        table = result.ae[benefit]
        assert not table.empty
        # Total actuals ~ Poisson(target) against a target-calibrated expected,
        # so overall A/E sits within the 5-sigma sampling-noise band of 1.0.
        tol = ae_tolerance(small_assumptions.targets[benefit])
        assert overall_ae(table) == pytest.approx(1.0, abs=tol)


def test_baseline_banded_ae_near_one(medium_assumptions: Assumptions) -> None:
    result = run_pipeline(medium_assumptions)
    for benefit in BenefitType:
        table = result.ae[benefit]
        table["AgeBand"] = (table["Age"] // 5 * 5).astype(int)
        banded = table.groupby(["AgeBand", "Gender"], as_index=False)[["Actual", "Expected"]].sum()
        # only bands with meaningful exposure (thin bands are sampling-noisy;
        # lapse trims exposure so thresholds are stricter than pre-lapse)
        sel = banded[banded["Expected"] >= 15.0]
        ratios = (sel["Actual"] / sel["Expected"]).to_numpy()
        assert len(ratios) > 10
        assert np.all(ratios > 0.4), f"{benefit.value} banded A/E below 0.4"
        assert np.all(ratios < 1.6), f"{benefit.value} banded A/E above 1.6"


def test_auto_calibrate_collapses_ae(small_assumptions: Assumptions) -> None:
    from datetime import date

    shocked = small_assumptions.model_copy(
        update={
            "expected_basis": "auto_calibrate",
            "shocks": [
                ShockSegment(
                    name="covid",
                    start_date=date(2020, 1, 1),
                    end_date=date(2022, 12, 31),
                    factors={BenefitType.DEATH: 2.5},
                )
            ],
        }
    )
    result = run_pipeline(shocked)
    table = result.ae[BenefitType.DEATH]
    assert overall_ae(table) == pytest.approx(1.0, abs=1e-6)


def test_investigation_basis_shows_control_deviation(small_assumptions: Assumptions) -> None:
    from datetime import date

    shocked = small_assumptions.model_copy(
        update={
            "shocks": [
                ShockSegment(
                    name="covid",
                    start_date=date(2020, 1, 1),
                    end_date=date(2022, 12, 31),
                    factors={BenefitType.DEATH: 2.5},
                )
            ]
        }
    )
    result = run_pipeline(shocked)
    table = result.ae[BenefitType.DEATH]
    window = table[table["Year"].isin([2020, 2021, 2022])]
    assert float(window["Actual"].sum() / window["Expected"].sum()) > 1.1


def test_baseline_termination_ae_near_one(medium_assumptions: Assumptions) -> None:
    from experience.analysis.termination import overall_termination_ae

    result = run_pipeline(medium_assumptions)
    term = result.termination_ae[BenefitType.IP]
    assert not term.empty
    # claims are simulated from exactly these curves -> A/E ~= 1 by construction
    assert overall_termination_ae(term) == pytest.approx(1.0, abs=0.15)


def test_recovery_control_visible_in_termination_ae(small_assumptions: Assumptions) -> None:
    from datetime import date

    from experience.analysis.termination import overall_termination_ae
    from experience.assumptions.controls import RecoverySegment
    from experience.domain.enums import DiagnosisCategory

    controlled = small_assumptions.model_copy(
        update={
            "ip_recovery": [
                RecoverySegment(
                    start_date=date(2015, 1, 1),
                    end_date=date(2024, 12, 31),
                    factors={DiagnosisCategory.MENTAL_HEALTH: 2.0},
                )
            ]
        }
    )
    ctrl = run_pipeline(controlled)

    term_ctrl = ctrl.termination_ae[BenefitType.IP]
    mh = term_ctrl[term_ctrl["Diagnosis"] == DiagnosisCategory.MENTAL_HEALTH.value]
    others = term_ctrl[term_ctrl["Diagnosis"] != DiagnosisCategory.MENTAL_HEALTH.value]
    # doubled recovery rates -> observed/assumed ~= 2 for the affected diagnosis
    assert overall_termination_ae(mh) > 1.5
    assert overall_termination_ae(others) == pytest.approx(1.0, abs=0.3)
    # incidence A/E is deliberately unaffected by termination controls
    tol = ae_tolerance(small_assumptions.targets[BenefitType.IP])
    assert overall_ae(ctrl.ae[BenefitType.IP]) == pytest.approx(1.0, abs=tol)


def test_neutral_recovery_segment_is_noop(small_assumptions: Assumptions) -> None:
    from datetime import date

    from experience.assumptions.controls import RecoverySegment
    from experience.domain.enums import DiagnosisCategory

    neutral = small_assumptions.model_copy(
        update={
            "ip_recovery": [
                RecoverySegment(
                    start_date=date(2015, 1, 1),
                    end_date=date(2024, 12, 31),
                    factors={DiagnosisCategory.MENTAL_HEALTH: 1.0},
                )
            ]
        }
    )
    base = run_pipeline(small_assumptions)
    ctrl = run_pipeline(neutral)
    assert base.termination_ae[BenefitType.IP].equals(ctrl.termination_ae[BenefitType.IP])
