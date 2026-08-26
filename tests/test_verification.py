"""Pre-Streamlit verification gate (HANDOVER.md §9a).

Run with:  pytest -m verification

Asserts, on a medium-size deterministic run:
1. baseline A/E ~= 1.0 by construction;
2. control sensitivity is observable in the right direction/window;
3. A/E charts are emitted to artifacts/ alongside a pass/fail summary JSON.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from conftest import ae_tolerance
from experience.analysis.ae import overall_ae
from experience.application.orchestrator import run_pipeline
from experience.assumptions.controls import ShockSegment, VolatilitySegment
from experience.domain.enums import BenefitType

pytestmark = pytest.mark.verification

ARTIFACTS = Path(__file__).resolve().parent.parent / "artifacts"


def _assert_report_written(report_dir: Path) -> dict:
    summary_path = report_dir / "summary.json"
    assert summary_path.exists(), f"missing {summary_path}"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    for benefit in BenefitType:
        year_png = report_dir / f"ae_{benefit.value.lower()}_by_year.png"
        age_png = report_dir / f"ae_{benefit.value.lower()}_age_gender.png"
        assert year_png.exists(), f"missing {year_png}"
        assert age_png.exists(), f"missing {age_png}"
        assert (report_dir / f"ae_{benefit.value.lower()}.csv").exists()
        assert (report_dir / f"ae_{benefit.value.lower()}_by_year.csv").exists()
        assert (report_dir / f"ae_{benefit.value.lower()}_age_gender.csv").exists()
    return summary


def test_verification_baseline(medium_assumptions) -> None:
    report_dir = ARTIFACTS / "verification_baseline"
    result = run_pipeline(medium_assumptions, report_dir=report_dir)

    # 1. baseline A/E ~= 1 within Poisson sampling noise (5-sigma band)
    for benefit in BenefitType:
        tol = ae_tolerance(medium_assumptions.targets[benefit])
        assert overall_ae(result.ae[benefit]) == pytest.approx(1.0, abs=tol)

    # 3. charts + summary emitted
    summary = _assert_report_written(report_dir)
    for benefit in BenefitType:
        tol = ae_tolerance(medium_assumptions.targets[benefit])
        assert summary["benefits"][benefit.value]["overall_ae"] == pytest.approx(1.0, abs=tol)


def test_verification_controls_observable(medium_assumptions) -> None:
    controlled = medium_assumptions.model_copy(
        update={
            "shocks": [
                ShockSegment(
                    name="covid",
                    start_date=date(2020, 1, 1),
                    end_date=date(2022, 12, 31),
                    factors={BenefitType.DEATH: 2.0},
                )
            ],
            "volatility": [
                VolatilitySegment(
                    benefit=BenefitType.IP,
                    start_date=date(2015, 1, 1),
                    end_date=date(2024, 12, 31),
                    sigma=0.3,
                )
            ],
        }
    )
    report_dir = ARTIFACTS / "verification_controls"
    result = run_pipeline(controlled, report_dir=report_dir)

    # shock: death A/E elevated inside the window; with a fixed claim target,
    # mass is correspondingly shifted out of the rest of the period
    ae_death = result.ae[BenefitType.DEATH]
    window = ae_death[ae_death["Year"].isin([2020, 2021, 2022])]
    outside = ae_death[~ae_death["Year"].isin([2020, 2021, 2022])]
    assert float(window["Actual"].sum() / window["Expected"].sum()) > 1.15
    assert float(outside["Actual"].sum() / outside["Expected"].sum()) < 0.9

    # charts emitted for the controlled run too
    _assert_report_written(report_dir)
