"""Preset contract tests (REMAINING-WORK.md section 2, 'Tests to add')."""

from __future__ import annotations

import pandas as pd
import pytest

from conftest import ae_tolerance
from experience import (
    Assumptions,
    BenefitType,
    list_presets,
    load_preset,
    overall_ae,
    run_pipeline,
)
from experience.domain.errors import ConfigurationError

SMALL_TARGETS = {
    BenefitType.DEATH: 50,
    BenefitType.CI: 120,
    BenefitType.TPD: 80,
    BenefitType.IP: 150,
}


def _small(name: str) -> Assumptions:
    """A preset scaled down for fast tests (same controls, fewer policies)."""
    return load_preset(name).model_copy(
        update={"n_policies": 5_000, "targets": dict(SMALL_TARGETS)}
    )


@pytest.mark.parametrize("name", list_presets())
def test_preset_loads_and_is_consistent(name: str) -> None:
    assumptions = load_preset(name)
    assumptions.check_consistency()
    assert assumptions.seed == 42


def test_unknown_preset_raises_configuration_error() -> None:
    with pytest.raises(ConfigurationError):
        load_preset("no_such_preset")


def test_list_presets_is_stable() -> None:
    assert list_presets() == sorted(list_presets())


def test_standard_mortality_keeps_layer_a_and_relaxes_layer_b() -> None:
    preset = load_preset("standard_mortality")
    base = Assumptions()
    assert preset.base_rates == base.base_rates
    assert preset.actuarial_assumptions != base.actuarial_assumptions
    assert preset.actuarial_assumptions.calibrate_to_target is False


def test_standard_mortality_shifts_death_ae_above_one() -> None:
    preset_run = run_pipeline(_small("standard_mortality"))
    base = Assumptions().model_copy(update={"n_policies": 5_000, "targets": dict(SMALL_TARGETS)})
    base_run = run_pipeline(base)

    # Layer A (and the seed) untouched => identical actual claims
    pd.testing.assert_frame_equal(preset_run.store.death_claims, base_run.store.death_claims)

    base_ae = overall_ae(base_run.ae[BenefitType.DEATH])
    preset_ae = overall_ae(preset_run.ae[BenefitType.DEATH])
    tol = ae_tolerance(SMALL_TARGETS[BenefitType.DEATH])
    assert base_ae == pytest.approx(1.0, abs=tol)
    assert preset_ae > 1.05


def test_covid_preset_concentrates_death_claims_in_window() -> None:
    run = run_pipeline(_small("covid"))
    table = run.ae[BenefitType.DEATH]
    window = table[table["Year"].isin([2020, 2021, 2022])]
    outside = table[~table["Year"].isin([2020, 2021, 2022])]

    in_window = float(window["Actual"].sum() / window["Expected"].sum())
    out_of_window = float(outside["Actual"].sum() / outside["Expected"].sum())
    assert in_window > 1.0
    assert out_of_window < 1.0
