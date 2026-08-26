"""Lapse model tests (REMAINING-WORK.md §1).

Covers: determinism, the no-lapse bit-for-bit regression guard, benefit-level
person-years ordering, lapsed <= no-lapse exposure, A/E ~= 1 with lapse on,
and the ExposureRecord column contract with the new fields.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from conftest import ae_tolerance
from experience.analysis.ae import overall_ae
from experience.application.orchestrator import run_pipeline
from experience.assumptions.model import Assumptions
from experience.domain.datastore import DataStore
from experience.domain.enums import BenefitType
from experience.domain.schemas import ExposureRecord
from experience.rates.lapse import (
    DEFAULT_LAPSE_MODEL,
    LapseModel,
    base_rate_for,
    effective_expiry,
)
from experience.simulation.exposure import generate_exposure

FIXTURE = Path(__file__).parent / "fixtures" / "exposure_pre_lapse.csv"
DATE_COLS = ("date_of_birth", "policy_issue_date", "policy_expiry_date")


def _exposure(assumptions: Assumptions) -> pd.DataFrame:
    return generate_exposure(assumptions, np.random.default_rng(assumptions.seed))


def _person_years(exposure: pd.DataFrame, benefit: BenefitType) -> tuple[float, float]:
    """(total person-years, mean person-years per policy holding the benefit)."""
    issue = pd.to_datetime(exposure["policy_issue_date"]).to_numpy()
    expiry = effective_expiry(exposure, benefit)
    ss = np.datetime64("2015-01-01")
    se = np.datetime64("2024-12-31")
    start = np.maximum(issue, ss)
    end = np.minimum(expiry, se)
    days = (end - start).astype("timedelta64[D]").astype(np.int64)
    py = np.where(days > 0, days / 365.25, 0.0)
    has = exposure[f"has_{benefit.value.lower()}"].to_numpy()
    total = float(py.sum())
    per_policy = float(py[has].mean()) if has.any() else 0.0
    return total, per_policy


# ---------------------------------------------------------------------------
# Columns & determinism
# ---------------------------------------------------------------------------


def test_lapse_columns_present(small_assumptions: Assumptions) -> None:
    df = _exposure(small_assumptions)
    for col in (
        "premium_type",
        "inside_super",
        "death_lapse_date",
        "ci_lapse_date",
        "tpd_lapse_date",
        "ip_lapse_date",
    ):
        assert col in df.columns, f"exposure missing column {col}"
    assert set(df["premium_type"].unique()) <= {"Stepped", "Level"}


def test_lapse_determinism(small_assumptions: Assumptions) -> None:
    a = small_assumptions
    d1 = _exposure(a)
    d2 = _exposure(a)
    pd.testing.assert_frame_equal(d1, d2)


def test_lapse_dates_bounded_and_respect_attachment(small_assumptions: Assumptions) -> None:
    df = _exposure(small_assumptions)
    ss = date(2015, 1, 1)
    for b in BenefitType:
        col = f"{b.value.lower()}_lapse_date"
        has = df[f"has_{b.value.lower()}"]
        # a benefit the policy does not carry cannot lapse
        assert df.loc[~has, col].isna().all(), f"{b.value} lapse date set without benefit"
        lapsed = pd.to_datetime(df.loc[has, col].dropna())
        expiry = pd.to_datetime(df.loc[has, "policy_expiry_date"]).dropna()
        assert (lapsed <= expiry.reindex(lapsed.index)).all(), f"{b.value} lapse after expiry"
        assert (lapsed >= pd.Timestamp(ss)).all(), f"{b.value} lapse before study start"


# ---------------------------------------------------------------------------
# Regression guard: lapse=None reproduces the pre-lapse exposure
# ---------------------------------------------------------------------------


def test_no_lapse_reproduces_pre_lapse_exposure() -> None:
    a = Assumptions(n_policies=2_000, lapse=None)
    df = _exposure(a)
    fixture = pd.read_csv(FIXTURE)
    for c in DATE_COLS:
        df[c] = pd.to_datetime(df[c])
        fixture[c] = pd.to_datetime(fixture[c])
    pre_cols = list(fixture.columns)
    pd.testing.assert_frame_equal(
        df[pre_cols].reset_index(drop=True), fixture.reset_index(drop=True), check_dtype=False
    )


def test_no_lapse_columns_neutral(small_assumptions: Assumptions) -> None:
    a = small_assumptions.model_copy(update={"lapse": None})
    df = _exposure(a)
    assert (df["premium_type"] == "Stepped").all()
    assert (~df["inside_super"]).all()
    for b in BenefitType:
        assert df[f"{b.value.lower()}_lapse_date"].isna().all()


# ---------------------------------------------------------------------------
# Benefit-level ordering & exposure shrinkage
# ---------------------------------------------------------------------------


def test_person_years_ordered_ip_tpd_ci_death(small_assumptions: Assumptions) -> None:
    df = _exposure(small_assumptions)
    per_policy = {b: _person_years(df, b)[1] for b in BenefitType}
    # higher benefit multiplier => more lapse => shorter exposure
    assert per_policy[BenefitType.IP] < per_policy[BenefitType.TPD]
    assert per_policy[BenefitType.TPD] < per_policy[BenefitType.CI]
    assert per_policy[BenefitType.CI] < per_policy[BenefitType.DEATH]


def test_lapsed_exposure_le_no_lapse(small_assumptions: Assumptions) -> None:
    with_lapse = _exposure(small_assumptions)
    a_nolapse = small_assumptions.model_copy(update={"lapse": None})
    no_lapse = _exposure(a_nolapse)
    for b in BenefitType:
        total_with, per_with = _person_years(with_lapse, b)
        total_no, per_no = _person_years(no_lapse, b)
        assert total_with <= total_no + 1e-9, f"{b.value} lapsed exposure exceeds no-lapse"
        assert per_with <= per_no + 1e-9, f"{b.value} per-policy lapsed exposure exceeds no-lapse"


# ---------------------------------------------------------------------------
# A/E stays ~1 with lapse on
# ---------------------------------------------------------------------------


def test_ae_with_lapse_still_one(medium_assumptions: Assumptions) -> None:
    result = run_pipeline(medium_assumptions)
    for b in BenefitType:
        tol = ae_tolerance(medium_assumptions.targets[b])
        assert overall_ae(result.ae[b]) == pytest.approx(1.0, abs=tol), f"{b.value} A/E != 1"


# ---------------------------------------------------------------------------
# Column contract with the new fields
# ---------------------------------------------------------------------------


def test_exposure_record_roundtrip_with_lapse_fields() -> None:
    rec = ExposureRecord(
        policy_id="POL-000001",
        date_of_birth=pd.Timestamp("1980-05-01").date(),
        gender="Male",
        occupation_class="White Collar",
        smoker_status="Non-Smoker",
        state="NSW",
        distribution_channel="Super Default",
        death_sum_insured=500_000.0,
        ci_sum_insured=100_000.0,
        tpd_sum_insured=200_000.0,
        ip_monthly_benefit=4_000.0,
        has_death=True,
        has_ci=True,
        has_tpd=True,
        has_ip=True,
        policy_issue_date=pd.Timestamp("2015-03-01").date(),
        policy_expiry_date=pd.Timestamp("2045-03-01").date(),
        premium_type="Level",
        inside_super=True,
        death_lapse_date=None,
        ci_lapse_date=pd.Timestamp("2019-06-01").date(),
        tpd_lapse_date=None,
        ip_lapse_date=pd.Timestamp("2020-01-15").date(),
    )
    rt = ExposureRecord.model_validate(rec.model_dump())
    assert rt == rec


def test_datastore_validate_accepts_generated_exposure(small_assumptions: Assumptions) -> None:
    df = _exposure(small_assumptions)
    empty = pd.DataFrame(columns=[])
    store = DataStore(
        exposure=df,
        death_claims=empty,
        ci_claims=empty,
        tpd_claims=empty,
        ip_claims=empty,
        benchmarks={b: pd.DataFrame({"Age": [18], "Gender": ["Male"]}) for b in BenefitType},
    )
    store.validate()  # must not raise


# ---------------------------------------------------------------------------
# Model helpers
# ---------------------------------------------------------------------------


def test_default_lapse_model_tables() -> None:
    m = DEFAULT_LAPSE_MODEL
    assert m.base_rates_stepped[0] == 0.070
    assert m.base_rates_level[1] == 0.100
    assert m.floors.stepped == 0.020
    assert m.floors.level == 0.015
    assert m.benefit_mult[BenefitType.IP] == 1.30
    assert m.benefit_mult[BenefitType.DEATH] == 0.70
    assert m.premium_mult["Level"] == 0.65
    assert m.super_mult["Yes"] == 0.55
    # floors beyond 15 years
    assert base_rate_for(m, "Stepped", 30) == m.floors.stepped
    assert base_rate_for(m, "Level", 20) == m.floors.level
    assert base_rate_for(m, "Stepped", 15) == m.base_rates_stepped[15]
    # frozen model: attribute reassignment is rejected (same pattern as BaseRates)
    assert isinstance(m, LapseModel)
    with pytest.raises(ValidationError):
        m.benefit_mult = {BenefitType.DEATH: 0.5}  # type: ignore[misc]


def test_effective_expiry_na_t_and_missing_column(small_assumptions: Assumptions) -> None:
    df = _exposure(small_assumptions)
    b = BenefitType.IP
    exp_full = effective_expiry(df, b)
    exp_na = effective_expiry(df.drop(columns=[f"{b.value.lower()}_lapse_date"]), b)
    exp_raw = pd.to_datetime(df["policy_expiry_date"]).to_numpy().astype("datetime64[D]")
    # NaT lapse dates -> unchanged; missing column -> policy expiry
    assert np.array_equal(exp_na, exp_raw)
    assert np.all(exp_full <= exp_raw)
    # where the benefit is held and lapsed, effective expiry equals the lapse date
    lapsed = df[f"{b.value.lower()}_lapse_date"].notna()
    assert (
        exp_full[lapsed.to_numpy()]
        == pd.to_datetime(df[f"{b.value.lower()}_lapse_date"]).to_numpy()[lapsed.to_numpy()]
    ).all()
