"""Layer B — actuarial assumptions (the EXPECTED basis).

These tables drive *how Expected is calculated* and nothing else: expected
incidence counts (age rates, gender factors, occupation multipliers, optional
calibration to target) and assumed termination/recovery curves. They are never
used to generate actual claims — that is strictly Layer A (``base_rates.py``),
with the date-bounded knobs (drift/volatility/shocks/ip_recovery) applied on top.

By default this layer equals the base rates (``DEFAULT_ACTUARIAL_ASSUMPTIONS``
is derived from ``DEFAULT_BASE_RATES``), so baseline A/E ~= 1.0 by construction;
users tweak it independently (YAML/JSON or Python) to investigate how actual
experience deviates from their own assumption set.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from experience.domain.enums import BenefitType, DiagnosisCategory
from experience.rates.base_rates import DEFAULT_BASE_RATES, BaseRates
from experience.rates.incidence_model import IncidenceModel


class ActuarialAssumptions(BaseModel):
    """Layer B: the assumption tables behind how EXPECTED is calculated."""

    model_config = ConfigDict(frozen=True)

    #: Expected incidence age-rate tables per 1,000 exposed person-years.
    expected_incidence_age_tables: dict[BenefitType, dict[int, float]]
    #: Fallback rate for ages missing from a table (Death interpolates instead).
    expected_incidence_default_rates: dict[BenefitType, float]
    #: Female / male factor applied to the expected incidence rates.
    gender_factors: dict[BenefitType, float]
    #: Per-occupation multipliers on expected incidence (no selection weights —
    #: population composition is a generation concern of Layer A).
    occupation_multipliers: dict[str, dict[BenefitType, float]]
    #: Assumed monthly recovery/termination curves per diagnosis category (IP only).
    assumed_recovery_curves: dict[BenefitType, dict[DiagnosisCategory, list[float]]]
    #: Scale expected counts so their total equals the claim target (keeps
    #: baseline A/E ~= 1). Pure rate x exposure when False.
    calibrate_to_target: bool = True

    @property
    def incidence_model(self) -> IncidenceModel:
        """Numeric view consumed by the expected-basis code path."""
        return IncidenceModel(
            age_tables=self.expected_incidence_age_tables,
            default_rates=self.expected_incidence_default_rates,
            gender_factors=self.gender_factors,
            occupation_multipliers=self.occupation_multipliers,
        )


def actuarial_from_base(
    base: BaseRates, *, calibrate_to_target: bool = True
) -> ActuarialAssumptions:
    """Trigger: set the actuarial assumption equal to the base actual rates.

    This is the manual "anchor expected to the generation basis" operation —
    run it whenever the base rates change and you want A/E back at ~1.0 before
    applying your own assumption tweaks on top.
    """
    return ActuarialAssumptions(
        expected_incidence_age_tables={b: dict(t) for b, t in base.incidence_age_tables.items()},
        expected_incidence_default_rates=dict(base.incidence_default_rates),
        gender_factors=dict(base.gender_factors),
        occupation_multipliers={
            occ: spec.to_multipliers() for occ, spec in base.occupation_classes.items()
        },
        assumed_recovery_curves={
            b: dict(curves) for b, curves in base.base_recovery_curves.items()
        },
        calibrate_to_target=calibrate_to_target,
    )


#: Layer B defaults equal Layer A by construction (baseline A/E ~= 1.0).
DEFAULT_ACTUARIAL_ASSUMPTIONS = actuarial_from_base(DEFAULT_BASE_RATES)
