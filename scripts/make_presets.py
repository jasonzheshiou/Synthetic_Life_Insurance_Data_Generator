"""Generate the preset YAML files under ``presets/`` (REMAINING-WORK.md §2).

Run:  python scripts/make_presets.py

Preset files are *data*, generated from the typed models so they always parse
back into valid ``Assumptions``. Regenerate whenever the Assumptions schema
changes. ``custom.yaml`` gets a commented header added on top of the full
template.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import yaml  # noqa: E402

from experience.assumptions.controls import (  # noqa: E402
    DriftSegment,
    RecoverySegment,
    ShockSegment,
)
from experience.assumptions.io import save_assumptions  # noqa: E402
from experience.assumptions.model import Assumptions  # noqa: E402
from experience.domain.enums import BenefitType, DiagnosisCategory  # noqa: E402
from experience.rates.actuarial import ActuarialAssumptions  # noqa: E402

PRESETS = ROOT / "presets"
EXPECTED = PRESETS / "expected"

CUSTOM_HEADER = """\
# =============================================================================
# custom.yaml - author-your-own starting point (REMAINING-WORK.md §2)
#
# This is a COMPLETE Assumptions document: every field is present with its
# default. Copy it, edit the values, and load with:
#
#     experience generate --assumptions path/to/your.yaml --out DIR
#
# Sections:
#   seed / study_start / study_end / n_policies / targets
#       - run identity and claim-count targets (all four benefits required)
#   expected_basis
#       - "investigation" (measure against your assumption tables) or
#         "auto_calibrate" (re-anchor expected to actuals; sanity only)
#   drift / volatility / shocks / ip_recovery
#       - date-bounded controls on ACTUALS. See docs/usage.md §6 for the
#         composition rule (multiplier = 1 + (drift-1) + sum(shock-1), x noise)
#       - and for neutral no-op values (slope 0, factor 1.0, sigma 0)
#   lapse
#       - the benefit-level lapse GLM model (null disables lapse)
#   base_rates
#       - Layer A: the rate tables that drive simulated ACTUALS
#   actuarial_assumptions
#       - Layer B: the tables that drive how EXPECTED is calculated
# =============================================================================
"""


def main() -> int:
    PRESETS.mkdir(parents=True, exist_ok=True)
    EXPECTED.mkdir(parents=True, exist_ok=True)

    # 1. baseline: plain Assumptions(), all controls empty.
    save_assumptions(Assumptions(), PRESETS / "baseline.yaml")

    # 2. covid: one shock segment 2020-01-01..2022-12-31, Death x1.15
    #    (matches the documented 2020-2022 death uplift).
    save_assumptions(
        Assumptions(
            shocks=[
                ShockSegment(
                    name="covid",
                    start_date=date(2020, 1, 1),
                    end_date=date(2022, 12, 31),
                    factors={BenefitType.DEATH: 1.15},
                )
            ]
        ),
        PRESETS / "covid.yaml",
    )

    # 3. mental_health_stress: a rising IP incidence trend (IP is the benefit
    #    line Mental Health dominates) plus faster MH recovery over the window.
    save_assumptions(
        Assumptions(
            drift=[
                DriftSegment(
                    benefit=BenefitType.IP,
                    start_date=date(2019, 1, 1),
                    end_date=date(2024, 12, 31),
                    slope_per_year=0.05,
                )
            ],
            ip_recovery=[
                RecoverySegment(
                    start_date=date(2019, 1, 1),
                    end_date=date(2024, 12, 31),
                    factors={DiagnosisCategory.MENTAL_HEALTH: 1.5},
                )
            ],
        ),
        PRESETS / "mental_health_stress.yaml",
    )

    # 4. custom: the complete commented template (full Assumptions, all fields).
    path = PRESETS / "custom.yaml"
    save_assumptions(Assumptions(), path)
    body = yaml.safe_load(path.read_text(encoding="utf-8"))
    text = CUSTOM_HEADER + yaml.safe_dump(body, sort_keys=False)
    path.write_text(text, encoding="utf-8")

    # 5. expected/standard_mortality: Layer-B fragment, Death rates ~10%
    #    lighter than the generation basis, calibration OFF so A/E visibly
    #    deviates from 1.0 (the investigation use case).
    base = Assumptions().actuarial_assumptions
    lighter_death = {
        age: round(rate * 0.9, 6)
        for age, rate in base.expected_incidence_age_tables[BenefitType.DEATH].items()
    }
    layer_b = ActuarialAssumptions(
        expected_incidence_age_tables={
            b: dict(t) if b is not BenefitType.DEATH else lighter_death
            for b, t in base.expected_incidence_age_tables.items()
        },
        expected_incidence_default_rates=dict(base.expected_incidence_default_rates),
        gender_factors=dict(base.gender_factors),
        occupation_multipliers={k: dict(v) for k, v in base.occupation_multipliers.items()},
        assumed_recovery_curves={b: dict(c) for b, c in base.assumed_recovery_curves.items()},
        calibrate_to_target=False,
    )
    (EXPECTED / "standard_mortality.yaml").write_text(
        "# Layer-B (actuarial assumption) preset: standard mortality ~10% lighter\n"
        "# than the generation basis, with target calibration OFF so Death A/E\n"
        "# visibly deviates from 1.0. Loaded via: experience generate --preset\n"
        "# standard_mortality  (or load_preset('standard_mortality')).\n"
        + yaml.safe_dump(
            {"actuarial_assumptions": layer_b.model_dump(mode="json")}, sort_keys=False
        ),
        encoding="utf-8",
    )

    for p in sorted(PRESETS.rglob("*.yaml")):
        print("wrote", p.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
