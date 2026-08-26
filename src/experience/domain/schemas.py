"""Pydantic row-level schemas defining the column contract of each dataset.

Generators build DataFrames directly (vectorised); these models are the single
source of truth for column names/types and validate sample rows in tests.
``DataStore.validate()`` checks that every DataFrame carries its schema's fields.
"""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from experience.domain.enums import BenefitType, ClaimOutcome, DiagnosisCategory, Gender


class _RowModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class ExposureRecord(_RowModel):
    """One policy in the unified exposure dataset."""

    policy_id: str = Field(pattern=r"^POL-\d{6}$")
    date_of_birth: date
    gender: Gender
    occupation_class: str
    smoker_status: str
    state: str
    distribution_channel: str
    death_sum_insured: float = Field(ge=0)
    ci_sum_insured: float = Field(ge=0)
    tpd_sum_insured: float = Field(ge=0)
    ip_monthly_benefit: float = Field(ge=0)
    has_death: bool
    has_ci: bool
    has_tpd: bool
    has_ip: bool
    policy_issue_date: date
    policy_expiry_date: date
    # --- lapse model (REMAINING-WORK §1) ------------------------------------
    #: Policy-level premium basis ("Stepped" / "Level"); used by all benefit lines.
    premium_type: str = "Stepped"
    #: Whether the policy sits inside a superannuation fund (Super* channels).
    inside_super: bool = False
    #: Benefit-level lapse dates; None = never lapsed before term end.
    death_lapse_date: date | None = None
    ci_lapse_date: date | None = None
    tpd_lapse_date: date | None = None
    ip_lapse_date: date | None = None


class _ClaimRecord(_RowModel):
    claim_id: str
    policy_id: str = Field(pattern=r"^POL-\d{6}$")
    claim_onset_date: date
    attained_age_at_onset: int = Field(ge=18, le=95)
    gender: Gender
    occupation_class: str
    claim_outcome: ClaimOutcome


class DeathClaimRecord(_ClaimRecord):
    death_sum_insured: float = Field(ge=0)
    decline_reason: str | None = None


class CIClaimRecord(_ClaimRecord):
    ci_sum_insured: float = Field(ge=0)
    primary_diagnosis_category: DiagnosisCategory
    specific_diagnosis: str
    decline_reason: str | None = None


class TPDClaimRecord(_ClaimRecord):
    tpd_sum_insured: float = Field(ge=0)
    primary_diagnosis_category: DiagnosisCategory
    specific_diagnosis: str
    decline_reason: str | None = None
    tpd_waiting_period: str
    tpd_benefit_period: str
    tpd_definition: str


class IPClaimRecord(_ClaimRecord):
    ip_monthly_benefit: float = Field(ge=0)
    primary_diagnosis_category: DiagnosisCategory
    specific_diagnosis: str
    decline_reason: str | None = None
    ip_waiting_period: str
    ip_benefit_period: str
    is_recovered: bool
    recovery_date: date | None = None
    termination_reason: str | None = None
    claim_duration_months: float = Field(ge=0, le=120)
    months_paid: int = Field(ge=0, le=120)


#: Schema per benefit (Death/CI/TPD/IP) used by the registry and DataStore.
CLAIM_SCHEMAS: dict[BenefitType, type[_ClaimRecord]] = {
    BenefitType.DEATH: DeathClaimRecord,
    BenefitType.CI: CIClaimRecord,
    BenefitType.TPD: TPDClaimRecord,
    BenefitType.IP: IPClaimRecord,
}
