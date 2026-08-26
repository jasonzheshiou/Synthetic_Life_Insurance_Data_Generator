"""One application entrypoint: assumptions -> DataStore + A/E results."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from experience.analysis.ae import compute_ae, overall_ae
from experience.analysis.termination import (
    TERMINATION_BENEFITS,
    compute_termination_ae,
    overall_termination_ae,
)
from experience.assumptions.model import Assumptions
from experience.domain.datastore import DataStore
from experience.domain.enums import BenefitType
from experience.simulation.benchmarks import ExpectedCells, build_benchmarks, expected_counts
from experience.simulation.claims import generate_claims
from experience.simulation.exposure import generate_exposure


@dataclass(frozen=True)
class PipelineResult:
    """Outputs of one pipeline run."""

    store: DataStore
    ae: dict[BenefitType, pd.DataFrame]  # per-benefit incidence A/E DataFrame
    termination_ae: dict[BenefitType, pd.DataFrame] = field(default_factory=dict)  # IP recovery A/E
    summary: dict[str, Any] = field(default_factory=dict)


def run_pipeline(
    assumptions: Assumptions | None = None, *, report_dir: Path | str | None = None
) -> PipelineResult:
    """Run the full deterministic pipeline.

    Args:
        assumptions: configuration; defaults to ``Assumptions()`` (seed=42).
        report_dir: if given, headless A/E charts + summary JSON are written here.

    Returns:
        PipelineResult with the validated DataStore, per-benefit A/E tables,
        and a small summary dict (claim counts, overall A/E per benefit).
    """
    assumptions = assumptions or Assumptions()
    assumptions.check_consistency()

    # Single RNG stream, fixed draw order => same seed implies identical output.
    rng = np.random.default_rng(assumptions.seed)

    exposure = generate_exposure(assumptions, rng)
    claims: dict[BenefitType, pd.DataFrame] = {}
    for benefit in BenefitType:  # fixed enum order
        claims[benefit] = generate_claims(benefit, exposure, assumptions, rng)

    # Per-cell expected counts (Layer B, calibrated) are computed ONCE per
    # benefit and reused by both the benchmark tables and the A/E analysis —
    # this is the heaviest grid computation in the pipeline.
    expected_cells: ExpectedCells = {
        benefit: expected_counts(benefit, exposure, assumptions) for benefit in BenefitType
    }
    benchmarks = build_benchmarks(exposure, assumptions, expected_cells)

    store = DataStore(
        exposure=exposure,
        death_claims=claims[BenefitType.DEATH],
        ci_claims=claims[BenefitType.CI],
        tpd_claims=claims[BenefitType.TPD],
        ip_claims=claims[BenefitType.IP],
        benchmarks=benchmarks,
        metadata={
            "seed": assumptions.seed,
            "fingerprint": assumptions.fingerprint(),
            "assumptions": assumptions.model_dump(mode="json"),
        },
    )
    store.validate()

    ae = compute_ae(store, assumptions, expected_cells)
    termination_ae = compute_termination_ae(store, assumptions)
    summary: dict[str, Any] = {
        "n_policies": int(len(exposure)),
        "fingerprint": assumptions.fingerprint(),
        "benefits": {},
    }
    for benefit in BenefitType:
        table = ae[benefit]
        entry: dict[str, Any] = {
            "claims": int(len(store.claims(benefit))),
            "overall_ae": round(overall_ae(table), 4) if len(table) else None,
        }
        if benefit in TERMINATION_BENEFITS and not termination_ae[benefit].empty:
            entry["overall_termination_ae"] = round(
                overall_termination_ae(termination_ae[benefit]), 4
            )
        summary["benefits"][benefit.value] = entry

    if report_dir is not None:
        from experience.application.report import write_report

        write_report(ae, store, Path(report_dir), termination_ae=termination_ae)

    return PipelineResult(store=store, ae=ae, termination_ae=termination_ae, summary=summary)
