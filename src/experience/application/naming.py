"""Informative output-directory tags for generated stores and reports.

Each tag encodes the preset (or "custom"), a short controls summary, and a
timestamp so the user can tell which sample produced a given output.

Example tags::

    baseline_20250703_143022
    high_shock_d1s2_20250703_143105
    custom_d1v1r2_20250703_143145
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from experience.assumptions.model import Assumptions

_CONTROL_LABELS = (
    ("drift", "d"),
    ("volatility", "v"),
    ("shocks", "s"),
    ("ip_recovery", "r"),
)


def _controls_summary(assumptions: Assumptions) -> str:
    """Short tag for non-empty control lists, e.g. ``d1s2`` (1 drift, 2 shocks)."""
    parts: list[str] = []
    for attr, label in _CONTROL_LABELS:
        count = len(getattr(assumptions, attr))
        if count:
            parts.append(f"{label}{count}")
    return "".join(parts)


def make_output_tag(
    assumptions: Assumptions,
    preset_name: str | None = None,
    *,
    timestamp: datetime | None = None,
) -> str:
    """Build an informative, filesystem-safe output tag.

    Parameters
    ----------
    assumptions:
        The assumptions that were (or will be) used for the run.
    preset_name:
        Human-readable preset name, if a preset was the source.
        ``None`` or empty yields ``"custom"``.
    timestamp:
        Override the clock (for tests). Defaults to ``datetime.now()``.

    Returns a string like ``baseline_d1s2_20250703_143022``.
    """
    name = (preset_name or "").strip() or "custom"
    # Keep only filesystem-safe characters in the preset name.
    name = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
    controls = _controls_summary(assumptions)
    ts = (timestamp or datetime.now()).strftime("%Y%m%d_%H%M%S")
    parts = [name, controls, ts]
    return "_".join(p for p in parts if p)


def make_output_dir(
    base_dir: Path | str,
    assumptions: Assumptions,
    preset_name: str | None = None,
    *,
    timestamp: datetime | None = None,
) -> Path:
    """Create (and return) a timestamped subdirectory under *base_dir*."""
    tag = make_output_tag(assumptions, preset_name, timestamp=timestamp)
    out = Path(base_dir) / tag
    out.mkdir(parents=True, exist_ok=True)
    return out
