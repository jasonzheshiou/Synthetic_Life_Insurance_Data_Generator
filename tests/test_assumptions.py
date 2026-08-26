"""Assumptions tests: defaults, serialisation round-trips, control resolution."""

from datetime import date

import pydantic
import pytest

from experience.assumptions.controls import (
    DriftSegment,
    RecoverySegment,
    ShockSegment,
    VolatilitySegment,
)
from experience.assumptions.io import load_assumptions, save_assumptions
from experience.assumptions.model import Assumptions
from experience.assumptions.resolve import (
    drift_factor,
    recovery_multiplier,
    shock_excess,
    volatility_sigma,
)
from experience.domain.constants import DEFAULT_TARGETS
from experience.domain.enums import BenefitType, DiagnosisCategory
from experience.domain.errors import ConfigurationError


def test_defaults_match_original() -> None:
    a = Assumptions()
    assert a.seed == 42
    assert a.study_start == date(2015, 1, 1)
    assert a.study_end == date(2024, 12, 31)
    assert a.n_policies == 250_000
    assert a.targets == dict(DEFAULT_TARGETS)
    assert a.expected_basis == "investigation"
    assert (a.drift, a.volatility, a.shocks, a.ip_recovery) == ([], [], [], [])


def test_invalid_study_period_raises() -> None:
    with pytest.raises(pydantic.ValidationError):
        Assumptions(study_start=date(2024, 1, 1), study_end=date(2015, 1, 1))


def test_negative_target_rejected() -> None:
    targets = dict(DEFAULT_TARGETS)
    targets[BenefitType.CI] = -5
    with pytest.raises(pydantic.ValidationError):
        Assumptions(targets=targets)


@pytest.mark.parametrize("suffix", [".yaml", ".json"])
def test_serialisation_round_trip(tmp_path, suffix: str) -> None:
    a = Assumptions(
        seed=7,
        n_policies=10_000,
        drift=[
            DriftSegment(
                start_date=date(2020, 1, 1), end_date=date(2022, 12, 31), slope_per_year=0.05
            )
        ],
        shocks=[
            ShockSegment(
                name="covid",
                start_date=date(2020, 1, 1),
                end_date=date(2022, 12, 31),
                factors={BenefitType.DEATH: 1.15},
            )
        ],
    )
    path = tmp_path / f"assumptions{suffix}"
    save_assumptions(a, path)
    loaded = load_assumptions(path)
    assert loaded == a


def test_load_missing_file_raises() -> None:
    with pytest.raises(ConfigurationError):
        load_assumptions("does/not/exist.yaml")


# ---------------------------------------------------------------------------
# Control resolution
# ---------------------------------------------------------------------------

DRIFT = [
    DriftSegment(start_date=date(2020, 1, 1), end_date=date(2022, 12, 31), slope_per_year=0.10)
]


def test_drift_factor_inside_and_outside_window() -> None:
    assert drift_factor(DRIFT, BenefitType.CI, date(2019, 6, 1)) == pytest.approx(1.0)
    # one year into the window -> 1 + 0.10 * ~1
    f = drift_factor(DRIFT, BenefitType.CI, date(2021, 1, 1))
    assert f == pytest.approx(1.0 + 0.10 * (365 / 365.25), rel=1e-3)
    assert drift_factor(DRIFT, BenefitType.CI, date(2023, 6, 1)) == pytest.approx(1.0)


def test_drift_latest_segment_wins_on_overlap() -> None:
    segs = [
        DriftSegment(start_date=date(2020, 1, 1), end_date=date(2024, 12, 31), slope_per_year=0.50),
        DriftSegment(
            start_date=date(2021, 1, 1), end_date=date(2022, 12, 31), slope_per_year=-0.20
        ),
    ]
    d = date(2021, 7, 1)
    years = (d - date(2021, 1, 1)).days / 365.25
    assert drift_factor(segs, BenefitType.TPD, d) == pytest.approx(1.0 - 0.20 * years, rel=1e-6)


def test_drift_benefit_scoping() -> None:
    segs = [
        DriftSegment(
            benefit=BenefitType.IP,
            start_date=date(2020, 1, 1),
            end_date=date(2024, 12, 31),
            slope_per_year=0.3,
        )
    ]
    assert drift_factor(segs, BenefitType.CI, date(2022, 1, 1)) == pytest.approx(1.0)
    assert drift_factor(segs, BenefitType.IP, date(2022, 1, 1)) > 1.0


SHOCKS = [
    ShockSegment(
        name="covid",
        start_date=date(2020, 1, 1),
        end_date=date(2022, 12, 31),
        factors={BenefitType.DEATH: 1.15},
    ),
    ShockSegment(
        name="heatwave",
        start_date=date(2021, 1, 1),
        end_date=date(2021, 12, 31),
        factors={BenefitType.DEATH: 1.05},
    ),
]


def test_shock_excess_sums_and_windows() -> None:
    assert shock_excess(SHOCKS, BenefitType.DEATH, date(2019, 1, 1)) == pytest.approx(0.0)
    assert shock_excess(SHOCKS, BenefitType.DEATH, date(2020, 6, 1)) == pytest.approx(0.15)
    assert shock_excess(SHOCKS, BenefitType.DEATH, date(2021, 6, 1)) == pytest.approx(0.20)
    assert shock_excess(SHOCKS, BenefitType.CI, date(2021, 6, 1)) == pytest.approx(0.0)


def test_neutral_controls_are_no_ops() -> None:
    d = [DriftSegment(start_date=date(2015, 1, 1), end_date=date(2024, 12, 31), slope_per_year=0.0)]
    s = [
        ShockSegment(
            name="none",
            start_date=date(2015, 1, 1),
            end_date=date(2024, 12, 31),
            factors={BenefitType.DEATH: 1.0},
        )
    ]
    v = [VolatilitySegment(start_date=date(2015, 1, 1), end_date=date(2024, 12, 31), sigma=0.0)]
    assert drift_factor(d, BenefitType.DEATH, date(2020, 1, 1)) == pytest.approx(1.0)
    assert shock_excess(s, BenefitType.DEATH, date(2020, 1, 1)) == pytest.approx(0.0)
    assert volatility_sigma(v, BenefitType.DEATH, date(2020, 1, 1)) == pytest.approx(0.0)


def test_volatility_sigma_latest_wins() -> None:
    segs = [
        VolatilitySegment(start_date=date(2015, 1, 1), end_date=date(2024, 12, 31), sigma=0.10),
        VolatilitySegment(
            benefit=BenefitType.CI,
            start_date=date(2020, 1, 1),
            end_date=date(2024, 12, 31),
            sigma=0.25,
        ),
    ]
    assert volatility_sigma(segs, BenefitType.CI, date(2021, 1, 1)) == pytest.approx(0.25)
    assert volatility_sigma(segs, BenefitType.TPD, date(2021, 1, 1)) == pytest.approx(0.10)


def test_recovery_multiplier() -> None:
    segs = [
        RecoverySegment(
            start_date=date(2022, 1, 1),
            end_date=date(2024, 12, 31),
            factors={DiagnosisCategory.MENTAL_HEALTH: 1.5},
        )
    ]
    assert recovery_multiplier(
        segs, DiagnosisCategory.MENTAL_HEALTH, date(2023, 1, 1)
    ) == pytest.approx(1.5)
    assert recovery_multiplier(segs, DiagnosisCategory.CANCER, date(2023, 1, 1)) == pytest.approx(
        1.0
    )
    assert recovery_multiplier(
        segs, DiagnosisCategory.MENTAL_HEALTH, date(2021, 1, 1)
    ) == pytest.approx(1.0)
