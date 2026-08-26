"""The typed ``Assumptions`` configuration (replaces string-keyed controls)."""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from experience.assumptions.controls import (
    DriftSegment,
    RecoverySegment,
    ShockSegment,
    VolatilitySegment,
)
from experience.domain.constants import (
    DEFAULT_SEED,
    DEFAULT_TARGETS,
    N_POLICIES_DEFAULT,
    STUDY_PERIOD_END,
    STUDY_PERIOD_START,
)
from experience.domain.enums import BenefitType
from experience.domain.errors import ConfigurationError
from experience.rates.actuarial import DEFAULT_ACTUARIAL_ASSUMPTIONS, ActuarialAssumptions
from experience.rates.base_rates import DEFAULT_BASE_RATES, BaseRates
from experience.rates.lapse import DEFAULT_LAPSE_MODEL, LapseModel

ExpectedBasis = Literal["investigation", "auto_calibrate"]


class Assumptions(BaseModel):
    """Complete configuration for one deterministic pipeline run.

    ``expected_basis``:
      - ``"investigation"`` (default): Expected is computed from the actuarial
        assumption layer's own base rates + controls applied to exposure — the
        user's assumption table. A/E then measures generated claims against it.
      - ``"auto_calibrate"`` (opt-in, sanity/regression only): benchmark
        multipliers are re-anchored so Expected matches actual accepted claims.

    Rate layers:
      - ``base_rates`` (Layer A): drives the simulated ACTUALS only.
      - ``actuarial_assumptions`` (Layer B): drives how EXPECTED is calculated;
        never touches generation. Defaults equal Layer A, so baseline A/E ~= 1.0.

    ``lapse``: benefit-level lapse model (REMAINING-WORK §1). ``None`` disables
    lapse entirely (regression path); the default applies the ported GLM rates.
    """

    model_config = ConfigDict(frozen=True)

    seed: int = DEFAULT_SEED
    study_start: date = STUDY_PERIOD_START
    study_end: date = STUDY_PERIOD_END
    n_policies: int = Field(default=N_POLICIES_DEFAULT, gt=0)
    targets: dict[BenefitType, int] = Field(default_factory=lambda: dict(DEFAULT_TARGETS))
    expected_basis: ExpectedBasis = "investigation"

    drift: list[DriftSegment] = Field(default_factory=list)
    volatility: list[VolatilitySegment] = Field(default_factory=list)
    shocks: list[ShockSegment] = Field(default_factory=list)
    ip_recovery: list[RecoverySegment] = Field(default_factory=list)

    #: Lapse model; ``None`` = no lapse (pre-lapse regression behaviour).
    lapse: LapseModel | None = DEFAULT_LAPSE_MODEL

    # --- rate layers (modular, user-tweakable; see experience.rates) --------
    base_rates: BaseRates = Field(default=DEFAULT_BASE_RATES)
    actuarial_assumptions: ActuarialAssumptions = Field(default=DEFAULT_ACTUARIAL_ASSUMPTIONS)

    @field_validator("study_end")
    @classmethod
    def _period_valid(cls, v: date, info) -> date:
        start = info.data.get("study_start")
        if start is not None and v <= start:
            raise ValueError(f"study_end {v} must be after study_start {start}")
        return v

    @field_validator("targets")
    @classmethod
    def _targets_positive(cls, v: dict[BenefitType, int]) -> dict[BenefitType, int]:
        for benefit, target in v.items():
            if target <= 0:
                raise ValueError(f"target for {benefit.value} must be > 0")
        return v

    def check_consistency(self) -> None:
        """Raise ``ConfigurationError`` on cross-field inconsistencies."""
        try:
            self.model_dump()
        except Exception as exc:  # pydantic re-raises as ValidationError
            raise ConfigurationError(str(exc)) from exc
        if set(self.targets) != set(BenefitType):
            missing = {b.value for b in BenefitType} - {b.value for b in self.targets}
            raise ConfigurationError(f"targets must cover all benefits; missing {missing}")

    def fingerprint(self) -> str:
        """Stable hash of the full configuration (for DataStore metadata)."""
        payload = self.model_dump_json().encode("utf-8")
        return hashlib.sha256(payload).hexdigest()[:16]
