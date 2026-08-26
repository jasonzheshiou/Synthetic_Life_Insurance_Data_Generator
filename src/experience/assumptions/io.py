"""YAML/JSON (de)serialisation of ``Assumptions``."""

from __future__ import annotations

from pathlib import Path

from experience.assumptions.model import Assumptions
from experience.domain.config_io import PathLike, dump_mapping, load_mapping, stringify
from experience.domain.errors import ConfigurationError


def load_assumptions(path: PathLike) -> Assumptions:
    """Load assumptions from a YAML or JSON file (by extension)."""
    p = Path(path)
    try:
        raw = load_mapping(p)
        return Assumptions.model_validate(_normalise(raw))
    except ConfigurationError:
        raise
    except Exception as exc:
        raise ConfigurationError(f"Invalid assumptions in {p}: {exc}") from exc


def save_assumptions(assumptions: Assumptions, path: PathLike) -> None:
    """Write assumptions to a YAML or JSON file (by extension)."""
    dump_mapping(stringify(assumptions.model_dump(mode="json")), Path(path))


def _normalise(raw: dict) -> dict:
    """Accept plain strings for enums (YAML-friendly)."""
    from experience.domain.enums import BenefitType

    if "targets" in raw and isinstance(raw["targets"], dict):
        raw["targets"] = {BenefitType(k): int(v) for k, v in raw["targets"].items()}
    return raw
