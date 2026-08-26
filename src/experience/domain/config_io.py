"""Shared YAML/JSON file IO for configuration documents.

Both ``experience.assumptions.io`` and ``experience.rates.io`` need the same
two operations: read a file as a plain mapping (JSON by ``.json`` extension,
YAML otherwise) and write a mapping back with enum/date values stringified.
Keeping them here means the parse/stringify behaviour — and the error types —
are defined exactly once.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from experience.domain.errors import ConfigurationError

PathLike = str | Path


def load_mapping(path: PathLike) -> dict:
    """Parse a YAML/JSON file into a plain mapping.

    Raises:
        ConfigurationError: missing file, unparseable content, or a non-mapping
            top level.
    """
    p = Path(path)
    if not p.exists():
        raise ConfigurationError(f"Configuration file not found: {p}")
    text = p.read_text(encoding="utf-8")
    try:
        raw = json.loads(text) if p.suffix.lower() == ".json" else yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise ConfigurationError(f"Cannot parse {p}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigurationError(f"{p} must contain a mapping at top level")
    return raw


def dump_mapping(data: dict, path: PathLike) -> None:
    """Write a plain mapping to a YAML/JSON file (by extension)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix.lower() == ".json":
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    else:
        p.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def stringify(value):
    """Recursively convert enum members/dates to plain strings for YAML/JSON.

    ``None``, ints, floats and bools pass through untouched; dict keys are
    stringified so ``StrEnum`` keys serialize cleanly.
    """
    if value is None or isinstance(value, (int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): stringify(v) for k, v in value.items()}
    if isinstance(value, list):
        return [stringify(v) for v in value]
    if hasattr(value, "value"):  # StrEnum member
        return value.value
    return str(value)
