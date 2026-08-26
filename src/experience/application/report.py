"""Headless A/E reporting (matplotlib, Agg backend — no display required).

Writes per-benefit charts (PNG), A/E tables (CSV) and a summary JSON to
``report_dir``.  The Streamlit layer reuses the same data structures; this
module is the only place in the package that imports matplotlib
(HANDOVER.md §9a/§11).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from experience.analysis.ae import overall_ae
from experience.domain.datastore import DataStore
from experience.domain.enums import BenefitType


def write_report(
    ae: dict[BenefitType, Any],
    store: DataStore,
    report_dir: Path | str,
    termination_ae: dict[BenefitType, Any] | None = None,
) -> list[Path]:
    """Write A/E charts (PNG), A/E tables (CSV) and summary JSON.

    Returns the list of written files.
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    d = Path(report_dir)
    d.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    summary: dict[str, Any] = {"benefits": {}}

    for benefit in BenefitType:
        table = ae[benefit]
        if table.empty:
            continue

        # --- full A/E table as CSV -------------------------------------------
        csv_path = d / f"ae_{benefit.value.lower()}.csv"
        table.to_csv(csv_path, index=False)
        written.append(csv_path)

        # --- A/E over time (all ages/genders aggregated) --------------------
        by_year = table.groupby("Year")[["Actual", "Expected"]].sum()
        by_year["AE"] = by_year["Actual"] / by_year["Expected"].replace(0, pd.NA)
        # --- plotting CSV: A/E by year ---------------------------------------
        by_year_csv = d / f"ae_{benefit.value.lower()}_by_year.csv"
        by_year.reset_index().to_csv(by_year_csv, index=False)
        written.append(by_year_csv)
        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.plot(by_year.index, by_year["AE"], marker="o", label=f"{benefit.value} A/E")
        ax.axhline(1.0, color="grey", linestyle="--", linewidth=1)
        ax.set_xlabel("Year")
        ax.set_ylabel("A/E ratio")
        ax.set_title(f"{benefit.value}: Actual vs Expected over time")
        ax.legend()
        fig.tight_layout()
        path = d / f"ae_{benefit.value.lower()}_by_year.png"
        fig.savefig(path, dpi=120)
        plt.close(fig)
        written.append(path)

        # --- A/E by age band x gender (mean over years) ---------------------
        table["AgeBand"] = (table["Age"] // 5 * 5).astype(int)
        banded = table.groupby(["AgeBand", "Gender"], as_index=False)[["Actual", "Expected"]].sum()
        banded["AE"] = banded["Actual"] / banded["Expected"].replace(0, pd.NA)
        # --- plotting CSV: A/E by age band x gender ---------------------------
        age_gender_csv = d / f"ae_{benefit.value.lower()}_age_gender.csv"
        banded.to_csv(age_gender_csv, index=False)
        written.append(age_gender_csv)
        fig, ax = plt.subplots(figsize=(9, 4.5))
        for gender in ("Male", "Female"):
            sub = banded[banded["Gender"] == gender]
            ax.plot(sub["AgeBand"], sub["AE"], marker="o", label=f"{gender} A/E")
        ax.axhline(1.0, color="grey", linestyle="--", linewidth=1)
        ax.set_xlabel("Attained age band (5-year)")
        ax.set_ylabel("A/E ratio")
        ax.set_title(f"{benefit.value}: A/E by age band and gender")
        ax.legend()
        fig.tight_layout()
        path = d / f"ae_{benefit.value.lower()}_age_gender.png"
        fig.savefig(path, dpi=120)
        plt.close(fig)
        written.append(path)

        summary["benefits"][benefit.value] = {
            "overall_ae": round(overall_ae(table), 4),
            "claims": int(len(store.claims(benefit))),
        }

    # --- termination (recovery) A/E over duration month (IP only) ----------
    if termination_ae:
        from experience.analysis.termination import overall_termination_ae

        for benefit, term in termination_ae.items():
            if term is None or term.empty:
                continue

            # --- termination A/E table as CSV ---------------------------------
            term_csv = d / f"ae_{benefit.value.lower()}_termination.csv"
            term.to_csv(term_csv, index=False)
            written.append(term_csv)

            by_month = term.groupby("DurationMonth", as_index=False)[["Exposed", "Recovered"]].sum()
            assumed_by_month = (
                term.assign(_exp=term["Exposed"] * term["AssumedRate"])
                .groupby("DurationMonth")["_exp"]
                .sum()
            )
            by_month["ExpectedRecoveries"] = assumed_by_month.reindex(
                by_month["DurationMonth"]
            ).to_numpy()
            with np.errstate(divide="ignore", invalid="ignore"):
                expected_rec = by_month["ExpectedRecoveries"].replace(0, np.nan)
                by_month["AE"] = np.where(
                    by_month["ExpectedRecoveries"] > 0,
                    by_month["Recovered"] / expected_rec,
                    np.nan,
                )
            # --- plotting CSV: termination A/E by month ------------------------
            termination_month_csv = (
                d / f"ae_{benefit.value.lower()}_termination_by_month.csv"
            )
            by_month.to_csv(termination_month_csv, index=False)
            written.append(termination_month_csv)
            fig, ax = plt.subplots(figsize=(8, 4.5))
            label = f"{benefit.value} termination A/E"
            ax.plot(by_month["DurationMonth"], by_month["AE"], marker="o", label=label)
            ax.axhline(1.0, color="grey", linestyle="--", linewidth=1)
            ax.set_xlabel("Claim duration month (0-based)")
            ax.set_ylabel("A/E ratio")
            ax.set_title(f"{benefit.value}: observed vs assumed recovery rate by duration month")
            ax.legend()
            fig.tight_layout()
            path = d / f"ae_{benefit.value.lower()}_termination_by_month.png"
            fig.savefig(path, dpi=120)
            plt.close(fig)
            written.append(path)
            summary["benefits"][benefit.value]["overall_termination_ae"] = round(
                overall_termination_ae(term), 4
            )

    (d / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    written.append(d / "summary.json")
    return written
