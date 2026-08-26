"""Manual trigger: set the actuarial assumption equal to the base actual rates.

The two rate layers are independent by design; this is the documented way to
re-anchor Layer B (Expected) to Layer A (base Actuals) so that baseline A/E
returns to ~1.0 before you apply your own assumption tweaks on top of Layer B.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from experience.rates.actuarial import actuarial_from_base

if TYPE_CHECKING:
    from experience.assumptions.model import Assumptions


def sync_actuarial_to_base(assumptions: Assumptions) -> Assumptions:
    """Return a copy of ``assumptions`` with its actuarial layer := base rates.

    Only the actuarial assumption block changes; seed, targets, knobs and the
    base rates themselves are untouched.
    """
    return assumptions.model_copy(
        update={"actuarial_assumptions": actuarial_from_base(assumptions.base_rates)}
    )


def sync_actuarial_file(path: str | Path) -> tuple[Assumptions, Assumptions]:
    """Sync the actuarial section of an assumptions file in place.

    Returns (before, after) so callers can report fingerprint changes.
    """
    from experience.assumptions.io import load_assumptions, save_assumptions

    before = load_assumptions(path)
    after = sync_actuarial_to_base(before)
    save_assumptions(after, path)
    return before, after
