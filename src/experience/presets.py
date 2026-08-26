"""Preset loader (REMAINING-WORK.md §2).

A preset is a ready-made ``Assumptions`` YAML file under ``presets/`` at the
repo root, so a low-skill user can pick a scenario instead of authoring YAML.
Names are registered explicitly in :data:`PRESET_FILES` (no importlib
discovery). Every preset is validated on load; invalid files raise
``ConfigurationError``.

``standard_mortality`` is special: it is a **Layer-B fragment** (an
``actuarial_assumptions`` block only) that overrides the default actuarial
layer — the "investigation" use case where the assumed mortality table
deliberately differs from the generation basis so A/E deviates from 1.0.
"""

from __future__ import annotations

from pathlib import Path

from experience.assumptions.io import load_assumptions
from experience.assumptions.model import Assumptions
from experience.domain.config_io import load_mapping
from experience.domain.errors import ConfigurationError
from experience.rates.actuarial import ActuarialAssumptions

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Registered presets: name -> file path relative to the repo root.
PRESET_FILES: dict[str, str] = {
    "baseline": "presets/baseline.yaml",
    "covid": "presets/covid.yaml",
    "mental_health_stress": "presets/mental_health_stress.yaml",
    "custom": "presets/custom.yaml",
    "standard_mortality": "presets/expected/standard_mortality.yaml",
}

#: Presets that are Layer-B fragments (an ``actuarial_assumptions`` block only)
#: rather than complete Assumptions documents.
_LAYER_B_ONLY: frozenset[str] = frozenset({"standard_mortality"})


def list_presets() -> list[str]:
    """Registered preset names in stable sorted order."""
    return sorted(PRESET_FILES)


def load_preset(name: str) -> Assumptions:
    """Load a registered preset as a complete, validated ``Assumptions``.

    Args:
        name: a preset name from :func:`list_presets`.

    Raises:
        ConfigurationError: unknown preset name, missing file, or invalid
            content (never a raw ValidationError/parse error).
    """
    rel = PRESET_FILES.get(name)
    if rel is None:
        known = ", ".join(sorted(PRESET_FILES))
        raise ConfigurationError(f"Unknown preset {name!r}; known presets: {known}")
    path = REPO_ROOT / rel
    if not path.exists():
        raise ConfigurationError(f"Preset file not found: {path}")
    try:
        if name in _LAYER_B_ONLY:
            return _load_layer_b_preset(path)
        return load_assumptions(path)
    except ConfigurationError:
        raise
    except Exception as exc:
        raise ConfigurationError(f"Invalid preset {name!r} in {path}: {exc}") from exc


def _load_layer_b_preset(path: Path) -> Assumptions:
    """Load a Layer-B fragment and apply it to the default Assumptions."""
    try:
        raw = load_mapping(path)
    except ConfigurationError:
        raise
    if "actuarial_assumptions" not in raw:
        raise ConfigurationError(f"{path} must contain an 'actuarial_assumptions' block")
    try:
        layer_b = ActuarialAssumptions.model_validate(raw["actuarial_assumptions"])
    except Exception as exc:
        raise ConfigurationError(f"Invalid actuarial_assumptions block in {path}: {exc}") from exc
    return Assumptions().model_copy(update={"actuarial_assumptions": layer_b})
