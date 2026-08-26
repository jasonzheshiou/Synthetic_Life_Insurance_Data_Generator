"""YAML/JSON (de)serialisation of the two rate layers.

Both models round-trip through plain mappings with string enum keys/values, so
users can edit either layer in a standalone file and load it back:

    experience generate --assumptions run.yaml   # assumptions embed both layers
    python -c "from experience.rates import load_base_rates; ..."  # standalone files
"""

from __future__ import annotations

from pathlib import Path

from experience.domain.config_io import PathLike, dump_mapping, load_mapping, stringify
from experience.domain.errors import ConfigurationError
from experience.rates.actuarial import ActuarialAssumptions
from experience.rates.base_rates import BaseRates


def load_base_rates(path: PathLike) -> BaseRates:
    """Load Layer A (base actual rates) from a YAML/JSON file."""
    try:
        return BaseRates.model_validate(load_mapping(Path(path)))
    except ConfigurationError:
        raise
    except Exception as exc:
        raise ConfigurationError(f"Invalid base rates in {path}: {exc}") from exc


def save_base_rates(rates: BaseRates, path: PathLike) -> None:
    """Write Layer A to a YAML/JSON file (by extension)."""
    dump_mapping(stringify(rates.model_dump(mode="json")), Path(path))


def load_actuarial_assumptions(path: PathLike) -> ActuarialAssumptions:
    """Load Layer B (actuarial assumptions / expected basis) from a YAML/JSON file."""
    try:
        return ActuarialAssumptions.model_validate(load_mapping(Path(path)))
    except ConfigurationError:
        raise
    except Exception as exc:
        raise ConfigurationError(f"Invalid actuarial assumptions in {path}: {exc}") from exc


def save_actuarial_assumptions(assumptions: ActuarialAssumptions, path: PathLike) -> None:
    """Write Layer B to a YAML/JSON file (by extension)."""
    dump_mapping(stringify(assumptions.model_dump(mode="json")), Path(path))
