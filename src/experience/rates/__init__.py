"""Modular rate layers: base actual rates (Layer A) vs actuarial assumptions (Layer B).

- ``BaseRates`` drives the simulated ACTUALS only (claim counts, attributes,
  terminations before knobs).
- ``ActuarialAssumptions`` drives how EXPECTED is calculated and nothing else.
- The date-bounded knobs in ``experience.assumptions.controls`` apply to actuals
  only; they never touch either layer's tables.

Both layers default to the same ported tables, so baseline A/E ~= 1.0 by
construction. Use :func:`sync_actuarial_to_base` (or the CLI command
``experience sync-actuarial``) to re-anchor Layer B to Layer A manually.
"""

from experience.rates.actuarial import (
    DEFAULT_ACTUARIAL_ASSUMPTIONS,
    ActuarialAssumptions,
    actuarial_from_base,
)
from experience.rates.base_rates import (
    DEFAULT_BASE_RATES,
    BaseRates,
    DiagnosisMixSpec,
    OccupationSpec,
)
from experience.rates.incidence_model import IncidenceModel
from experience.rates.io import (
    load_actuarial_assumptions,
    load_base_rates,
    save_actuarial_assumptions,
    save_base_rates,
)
from experience.rates.sync import sync_actuarial_file, sync_actuarial_to_base

__all__ = [
    "DEFAULT_ACTUARIAL_ASSUMPTIONS",
    "DEFAULT_BASE_RATES",
    "ActuarialAssumptions",
    "BaseRates",
    "DiagnosisMixSpec",
    "IncidenceModel",
    "OccupationSpec",
    "actuarial_from_base",
    "load_actuarial_assumptions",
    "load_base_rates",
    "save_actuarial_assumptions",
    "save_base_rates",
    "sync_actuarial_file",
    "sync_actuarial_to_base",
]
