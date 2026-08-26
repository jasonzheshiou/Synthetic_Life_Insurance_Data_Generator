"""Regenerate ``tests/fixtures/exposure_pre_lapse.csv`` (the no-lapse regression guard).

Run:  python scripts/snapshot_fixture.py   (or: make snapshot)

The fixture is the exposure produced by ``generate_exposure`` with
``lapse=None`` at seed 42 for 2,000 policies. ``tests/test_lapse.py`` asserts the
current generator reproduces it bit-for-bit, so this file must be regenerated
whenever the exposure columns or the no-lapse RNG draw order change.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402

from experience.assumptions.model import Assumptions  # noqa: E402
from experience.simulation.exposure import generate_exposure  # noqa: E402


def main() -> int:
    assumptions = Assumptions(n_policies=2_000, lapse=None)
    df = generate_exposure(assumptions, np.random.default_rng(42))
    out = ROOT / "tests" / "fixtures" / "exposure_pre_lapse.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print("rows:", len(df), "cols:", len(df.columns))
    print("saved:", out.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
