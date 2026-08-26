"""Domain layer tests: schemas, enums, registry completeness, IDs, DataStore."""

from datetime import date

import pandas as pd
import pytest

from experience.domain.datastore import DataStore
from experience.domain.enums import BenefitType, ClaimOutcome, DiagnosisCategory, Gender
from experience.domain.errors import AnalysisError, ValidationError
from experience.domain.ids import (
    make_claim_id,
    make_policy_id,
    validate_claim_id,
    validate_policy_id,
)
from experience.domain.registry import REGISTRY, get_descriptor
from experience.domain.schemas import (
    CIClaimRecord,
    DeathClaimRecord,
    ExposureRecord,
    IPClaimRecord,
    TPDClaimRecord,
)
from experience.rates import DEFAULT_BASE_RATES


def _exposure_dict() -> dict:
    return {
        "policy_id": make_policy_id(1),
        "date_of_birth": date(1980, 5, 1),
        "gender": Gender.MALE,
        "occupation_class": "White Collar",
        "smoker_status": "Non-Smoker",
        "state": "NSW",
        "distribution_channel": "Super Default",
        "death_sum_insured": 500_000.0,
        "ci_sum_insured": 100_000.0,
        "tpd_sum_insured": 200_000.0,
        "ip_monthly_benefit": 4_000.0,
        "has_death": True,
        "has_ci": True,
        "has_tpd": True,
        "has_ip": True,
        "policy_issue_date": date(2015, 3, 1),
        "policy_expiry_date": date(2045, 3, 1),
        "premium_type": "Stepped",
        "inside_super": False,
        "death_lapse_date": date(2020, 6, 1),
        "ci_lapse_date": None,
        "tpd_lapse_date": None,
        "ip_lapse_date": date(2019, 11, 15),
    }


def _claim_dict(benefit: BenefitType) -> dict:
    base = {
        "claim_id": make_claim_id(benefit, 7),
        "policy_id": make_policy_id(7),
        "claim_onset_date": date(2019, 6, 15),
        "attained_age_at_onset": 39,
        "gender": Gender.FEMALE,
        "occupation_class": "Professional",
        "claim_outcome": ClaimOutcome.ACCEPTED,
    }
    if benefit is BenefitType.DEATH:
        base["death_sum_insured"] = 500_000.0
        return base
    if benefit is BenefitType.CI:
        base.update(
            ci_sum_insured=100_000.0,
            primary_diagnosis_category=DiagnosisCategory.MENTAL_HEALTH,
            specific_diagnosis="Depression",
        )
        return base
    if benefit is BenefitType.TPD:
        base.update(
            tpd_sum_insured=200_000.0,
            primary_diagnosis_category=DiagnosisCategory.MUSCULOSKELETAL,
            specific_diagnosis="Back Disorder",
            tpd_waiting_period="6 months",
            tpd_benefit_period="To Age 65",
            tpd_definition="Any Occupation",
            is_terminated=True,
            termination_reason="Recovery",
            claim_duration_months=14.0,
        )
        return base
    base.update(
        ip_monthly_benefit=4_000.0,
        primary_diagnosis_category=DiagnosisCategory.MENTAL_HEALTH,
        specific_diagnosis="Anxiety",
        ip_waiting_period="30 days",
        ip_benefit_period="To Age 65",
        is_recovered=True,
        recovery_date=date(2020, 1, 1),
        termination_reason="Recovery/Return to Work",
        claim_duration_months=8.0,
        months_paid=7,
    )
    return base


@pytest.mark.parametrize("benefit", list(BenefitType))
def test_claim_schema_round_trip(benefit: BenefitType) -> None:
    model = {
        BenefitType.DEATH: DeathClaimRecord,
        BenefitType.CI: CIClaimRecord,
        BenefitType.TPD: TPDClaimRecord,
        BenefitType.IP: IPClaimRecord,
    }[benefit]
    record = model(**_claim_dict(benefit))
    assert model.model_validate(record.model_dump()) == record


def test_exposure_schema_round_trip() -> None:
    record = ExposureRecord(**_exposure_dict())
    assert ExposureRecord.model_validate(record.model_dump()) == record


def test_registry_has_all_four_benefits() -> None:
    assert set(REGISTRY) == set(BenefitType)
    for benefit, descriptor in REGISTRY.items():
        assert descriptor.benchmark_prefix.endswith("Per1000")
        assert descriptor.claim_schema is not None
        get_descriptor(benefit)


def test_get_descriptor_returns_registered_entry() -> None:
    for benefit in BenefitType:
        assert get_descriptor(benefit) is REGISTRY[benefit]


def test_occupation_classes_match_enum_and_weights_sum_to_one() -> None:
    from experience.domain.enums import OccupationClass

    occ = DEFAULT_BASE_RATES.occupation_classes
    assert set(occ) == {c.value for c in OccupationClass}
    total = sum(spec.weight for spec in occ.values())
    assert abs(total - 1.0) < 1e-9


def test_diagnosis_tables_cover_specific_diagnoses() -> None:
    mix = DEFAULT_BASE_RATES.diagnosis_mix
    tpd_cats = set(mix[BenefitType.TPD])
    ip_cats = set(mix[BenefitType.IP])
    ci_cats = set(mix[BenefitType.CI])
    # CI has its own ported mix (Cancer-led, no Musculoskeletal/Mental Health).
    assert ci_cats != tpd_cats
    assert ci_cats <= set(DEFAULT_BASE_RATES.specific_diagnoses)
    for table in (mix[BenefitType.CI], mix[BenefitType.TPD], mix[BenefitType.IP]):
        total = sum(spec.weight for spec in table.values())
        assert abs(total - 1.0) < 1e-9


def test_ci_diagnosis_mix_matches_original_weights() -> None:
    ci = DEFAULT_BASE_RATES.diagnosis_mix[BenefitType.CI]
    expected = {
        "Cancer": 0.48,
        "Cardiovascular": 0.22,
        "Neurological": 0.08,
        "Injury/Accident": 0.07,
        "Other": 0.15,
    }
    assert {cat.value: spec.weight for cat, spec in ci.items()} == expected


def test_id_formats() -> None:
    assert make_policy_id(1) == "POL-000001"
    validate_policy_id("POL-000042")
    with pytest.raises(ValidationError):
        validate_policy_id("POL000042")
    with pytest.raises(ValidationError):
        validate_policy_id("POL-1")

    assert make_claim_id(BenefitType.DEATH, 3) == "DTH-000003"
    validate_claim_id(make_claim_id(BenefitType.IP, 9), BenefitType.IP)
    with pytest.raises(ValidationError):
        validate_claim_id("IP-000009", BenefitType.TPD)


def _empty_frame(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame({c: [] for c in columns})


def test_datastore_validate_passes_on_conformant_store() -> None:
    exposure = pd.DataFrame([_exposure_dict()])
    store = DataStore(
        exposure=exposure,
        death_claims=pd.DataFrame([_claim_dict(BenefitType.DEATH)]),
        ci_claims=_empty_frame(list(CIClaimRecord.model_fields)),
        tpd_claims=_empty_frame(list(TPDClaimRecord.model_fields)),
        ip_claims=_empty_frame(list(IPClaimRecord.model_fields)),
        benchmarks={b: pd.DataFrame({"Age": [18], "Gender": ["Male"]}) for b in BenefitType},
    )
    store.validate()  # must not raise


def test_datastore_validate_raises_on_missing_columns() -> None:
    exposure = pd.DataFrame([_exposure_dict()]).drop(columns=["has_ip"])
    store = DataStore(
        exposure=exposure,
        death_claims=_empty_frame(list(DeathClaimRecord.model_fields)),
        ci_claims=_empty_frame(list(CIClaimRecord.model_fields)),
        tpd_claims=_empty_frame(list(TPDClaimRecord.model_fields)),
        ip_claims=_empty_frame(list(IPClaimRecord.model_fields)),
        benchmarks={b: pd.DataFrame({"Age": [18], "Gender": ["Male"]}) for b in BenefitType},
    )
    with pytest.raises(ValidationError, match="has_ip"):
        store.validate()


def test_datastore_benchmark_missing_raises_analysis_error() -> None:
    exposure = pd.DataFrame([_exposure_dict()])
    store = DataStore(
        exposure=exposure,
        death_claims=_empty_frame(list(DeathClaimRecord.model_fields)),
        ci_claims=_empty_frame(list(CIClaimRecord.model_fields)),
        tpd_claims=_empty_frame(list(TPDClaimRecord.model_fields)),
        ip_claims=_empty_frame(list(IPClaimRecord.model_fields)),
    )
    with pytest.raises(AnalysisError):
        store.benchmark(BenefitType.CI)
