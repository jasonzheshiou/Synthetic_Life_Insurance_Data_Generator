"""Experience: deterministic life insurance claims experience generator.

Public API (see HANDOVER.md for the rebuild contract):
- ``Assumptions``  — typed configuration (seed, study period, targets, controls).
- ``DataStore``    — typed container for generated data + benchmarks.
- ``run_pipeline`` — one application entrypoint: assumptions -> DataStore + results.

The ``ui`` subpackage (Streamlit) may import from this namespace only;
everything else in the package is implementation detail.
"""

from experience.analysis.ae import compute_ae, overall_ae
from experience.analysis.termination import compute_termination_ae, overall_termination_ae
from experience.application.naming import make_output_dir
from experience.application.orchestrator import PipelineResult, run_pipeline
from experience.assumptions.controls import (
    DriftSegment,
    RecoverySegment,
    ShockSegment,
    VolatilitySegment,
)
from experience.assumptions.io import load_assumptions, save_assumptions
from experience.assumptions.model import Assumptions
from experience.domain.datastore import DataStore
from experience.domain.enums import BenefitType, DiagnosisCategory
from experience.domain.errors import ExperienceError
from experience.io.storage import load_assumptions_from_store, load_store, save_store
from experience.presets import list_presets, load_preset
from experience.rates.actuarial import DEFAULT_ACTUARIAL_ASSUMPTIONS, ActuarialAssumptions
from experience.rates.base_rates import DEFAULT_BASE_RATES, BaseRates
from experience.rates.lapse import DEFAULT_LAPSE_MODEL, LapseModel

__all__ = [
    "Assumptions",
    "ActuarialAssumptions",
    "BaseRates",
    "BenefitType",
    "DEFAULT_ACTUARIAL_ASSUMPTIONS",
    "DEFAULT_BASE_RATES",
    "DEFAULT_LAPSE_MODEL",
    "DataStore",
    "DiagnosisCategory",
    "DriftSegment",
    "ExperienceError",
    "LapseModel",
    "PipelineResult",
    "RecoverySegment",
    "ShockSegment",
    "VolatilitySegment",
    "compute_ae",
    "compute_termination_ae",
    "list_presets",
    "load_assumptions",
    "load_assumptions_from_store",
    "load_preset",
    "load_store",
    "make_output_dir",
    "overall_ae",
    "overall_termination_ae",
    "run_pipeline",
    "save_assumptions",
    "save_store",
]
