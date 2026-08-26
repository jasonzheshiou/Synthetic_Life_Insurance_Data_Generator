"""Full-scale A/E scenario verification (deterministic, seed=42).

Runs the pipeline at full default scale (250k policies) for every control
scenario and asserts the intended behaviour of each:

  baseline                     -> overall A/E ~= 1.0 for all four benefits
  drift_death_up_2018_2024     -> Death A/E rises inside the window, mass shifts out
  shock_covid_2020_2022        -> Death spike exactly in 2020-2022, none outside
  volatility_ip_sigma_03       -> IP year-over-year variance up, mean unchanged
  ip_recovery_mental_health_x2 -> shorter MH claim durations / higher recovery rate
  noop_neutral_controls        -> neutral controls => output identical to baseline

All outputs are written under ``artifacts/scenario_verification/<scenario>/``:
A/E charts (by year + age/gender), per-benefit annual A/E CSVs, summary.json,
plus a top-level ``scenario_summary.json`` with every check result.

Exit code 0 iff all checks pass.
"""

from __future__ import annotations

import json
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))  # allow running without `pip install -e .`

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from experience.analysis.termination import overall_termination_ae  # noqa: E402
from experience.application.orchestrator import PipelineResult, run_pipeline  # noqa: E402
from experience.assumptions.controls import (  # noqa: E402
    DriftSegment,
    RecoverySegment,
    ShockSegment,
    VolatilitySegment,
)
from experience.assumptions.model import Assumptions  # noqa: E402
from experience.domain.enums import BenefitType, DiagnosisCategory  # noqa: E402

OUT_ROOT = ROOT / "artifacts" / "scenario_verification"

FULL_PERIOD_START = date(2015, 1, 1)
FULL_PERIOD_END = date(2024, 12, 31)


class Check:
    def __init__(self, name: str):
        self.name = name
        self.passed = False
        self.detail = ""

    def ok(self, detail: str) -> None:
        self.passed = True
        self.detail = detail

    def fail(self, detail: str) -> None:
        self.passed = False
        self.detail = detail


def ae_by_year(result: PipelineResult, benefit: BenefitType) -> pd.DataFrame:
    table = result.ae[benefit]
    by_year = table.groupby("Year")[["Actual", "Expected"]].sum().reset_index()
    by_year["AE"] = by_year["Actual"] / by_year["Expected"].replace(0, np.nan)
    return by_year


def expected_identical(result: PipelineResult, baseline: PipelineResult) -> bool:
    """True iff the incidence Expected cells are bit-identical to baseline.

    Expected is computed from Layer B (actuarial assumptions) + exposure; knobs
    (drift/shock/volatility/recovery) never touch either, so the *positive*
    expected cells must match exactly for every control scenario — the direct
    proof that controls affect actuals only.

    Only Expected > 0 cells are compared, in canonical (Age, Gender, Year)
    order. (Cells with Expected == 0 are artifacts of the actual side: a claim
    whose onset age crosses a year boundary can land in an age cell the
    age-at-year-start expected grid does not cover; those zero cells are driven
    by the actual claims, which legitimately differ under controls.)
    """
    for benefit in BenefitType:
        e_res = result.ae[benefit].query("Expected > 0")[["Age", "Gender", "Year", "Expected"]]
        e_base = baseline.ae[benefit].query("Expected > 0")[["Age", "Gender", "Year", "Expected"]]
        e_res = e_res.sort_values(["Age", "Gender", "Year"]).reset_index(drop=True)
        e_base = e_base.sort_values(["Age", "Gender", "Year"]).reset_index(drop=True)
        if not e_res.equals(e_base):
            return False
    return True


def assumed_rates_identical(result: PipelineResult, baseline: PipelineResult) -> bool:
    """True iff the IP termination *assumed* rates (A/E denominator) are unchanged.

    The assumed recovery curve (Layer B) is not touched by the ``ip_recovery``
    knob, so the AssumedRate column must be identical wherever exposure exists.
    """
    t_res = result.termination_ae[BenefitType.IP]
    t_base = baseline.termination_ae[BenefitType.IP]
    keys = ["Diagnosis", "DurationMonth"]
    merged = t_res[keys + ["AssumedRate"]].merge(
        t_base[keys + ["AssumedRate"]], on=keys, suffixes=("_r", "_b")
    )
    if merged.empty:
        return False
    return bool((merged["AssumedRate_r"] == merged["AssumedRate_b"]).all())


def add_expected_check(
    checks: list[Check], result: PipelineResult, baseline: PipelineResult, tag: str
) -> None:
    c = Check(f"expected_unchanged_{tag}")
    if expected_identical(result, baseline):
        c.ok("incidence Expected cells bit-identical to baseline (knobs never touch denominator)")
    else:
        c.fail("incidence Expected cells differ from baseline (knob leaked into Expected)")
    checks.append(c)


def window_ratio(by_year: pd.DataFrame, years: list[int]) -> float:
    sub = by_year[by_year["Year"].isin(years)]
    expected = float(sub["Expected"].sum())
    if expected <= 0:
        raise ValueError(f"zero expected claims in {years}")
    return float(sub["Actual"].sum() / expected)


def save_ae_csvs(result: PipelineResult, out_dir: Path) -> None:
    for benefit in BenefitType:
        by_year = ae_by_year(result, benefit)
        by_year.to_csv(out_dir / f"ae_{benefit.value.lower()}_by_year.csv", index=False)
    term = result.termination_ae[BenefitType.IP]
    if not term.empty:
        term.to_csv(out_dir / f"termination_ae_{BenefitType.IP.value.lower()}.csv", index=False)


def run_scenario(name: str, assumptions: Assumptions) -> tuple[PipelineResult, Path]:
    out_dir = OUT_ROOT / name
    result = run_pipeline(assumptions, report_dir=out_dir)
    save_ae_csvs(result, out_dir)
    return result, out_dir


def check_baseline(result: PipelineResult) -> list[Check]:
    checks: list[Check] = []
    for benefit in BenefitType:
        c = Check(f"baseline_overall_ae_{benefit.value.lower()}")
        ae = float(result.ae[benefit]["Actual"].sum() / result.ae[benefit]["Expected"].sum())
        if 0.95 <= ae <= 1.05:
            c.ok(f"overall A/E = {ae:.4f} (within [0.95, 1.05])")
        else:
            c.fail(f"overall A/E = {ae:.4f} outside [0.95, 1.05]")
        checks.append(c)
    term = result.termination_ae[BenefitType.IP]
    c = Check("baseline_termination_ae_ip")
    if not term.empty:
        tae = overall_termination_ae(term)
        if 0.9 <= tae <= 1.1:
            c.ok(f"overall IP termination A/E = {tae:.4f} (within [0.9, 1.1])")
        else:
            c.fail(f"overall IP termination A/E = {tae:.4f} outside [0.9, 1.1]")
    else:
        c.fail("IP termination A/E table is empty")
    checks.append(c)
    return checks


def check_drift(result: PipelineResult, baseline: PipelineResult) -> list[Check]:
    checks: list[Check] = []
    by_year = ae_by_year(result, BenefitType.DEATH)
    add_expected_check(checks, result, baseline, "drift")

    c = Check("drift_window_elevated")
    ratio_in = window_ratio(by_year, [2018, 2019, 2020, 2021, 2022, 2023, 2024])
    if ratio_in > 1.05:
        c.ok(f"Death A/E in 2018-2024 = {ratio_in:.4f} (> 1.05)")
    else:
        c.fail(f"Death A/E in 2018-2024 = {ratio_in:.4f}, expected > 1.05")
    checks.append(c)

    c = Check("drift_outside_window_shifted_down")
    ratio_out = window_ratio(by_year, [2015, 2016, 2017])
    if ratio_out < 0.9:
        c.ok(f"Death A/E in 2015-2017 = {ratio_out:.4f} (< 0.9; fixed-target mass shift)")
    else:
        c.fail(f"Death A/E in 2015-2017 = {ratio_out:.4f}, expected < 0.9")
    checks.append(c)

    c = Check("drift_trend_rising_within_window")
    window = by_year[by_year["Year"].isin(range(2018, 2025))].sort_values("Year")
    first, last = float(window.iloc[0]["AE"]), float(window.iloc[-1]["AE"])
    if last > first * 1.2:
        c.ok(f"Death A/E {first:.3f} (2018) -> {last:.3f} (2024), rising")
    else:
        c.fail(f"Death A/E {first:.3f} (2018) -> {last:.3f} (2024), not clearly rising")
    checks.append(c)

    for benefit in (BenefitType.CI, BenefitType.TPD, BenefitType.IP):
        c = Check(f"drift_other_benefit_unchanged_{benefit.value.lower()}")
        if result.store.claims(benefit).equals(baseline.store.claims(benefit)):
            c.ok(f"{benefit.value} claims bit-identical to baseline (no control applied)")
        else:
            c.fail(f"{benefit.value} claims differ from baseline unexpectedly")
        checks.append(c)
    return checks


def check_shock(result: PipelineResult, baseline: PipelineResult) -> list[Check]:
    checks: list[Check] = []
    by_year = ae_by_year(result, BenefitType.DEATH)
    add_expected_check(checks, result, baseline, "shock")

    c = Check("shock_spike_in_window")
    ratio_in = window_ratio(by_year, [2020, 2021, 2022])
    if ratio_in > 1.15:
        c.ok(f"Death A/E in 2020-2022 = {ratio_in:.4f} (> 1.15)")
    else:
        c.fail(f"Death A/E in 2020-2022 = {ratio_in:.4f}, expected > 1.15")
    checks.append(c)

    c = Check("shock_no_spike_outside_window")
    ratio_out = window_ratio(by_year, [y for y in range(2015, 2025) if y not in (2020, 2021, 2022)])
    if ratio_out < 0.9:
        c.ok(f"Death A/E outside window = {ratio_out:.4f} (< 0.9; mass shifted into spike)")
    else:
        c.fail(f"Death A/E outside window = {ratio_out:.4f}, expected < 0.9")
    checks.append(c)

    for benefit in (BenefitType.CI, BenefitType.TPD, BenefitType.IP):
        c = Check(f"shock_other_benefit_unchanged_{benefit.value.lower()}")
        if result.store.claims(benefit).equals(baseline.store.claims(benefit)):
            c.ok(f"{benefit.value} claims bit-identical to baseline (no control applied)")
        else:
            c.fail(f"{benefit.value} claims differ from baseline unexpectedly")
        checks.append(c)
    return checks


def check_volatility(result: PipelineResult, baseline: PipelineResult) -> list[Check]:
    checks: list[Check] = []
    ip_now = ae_by_year(result, BenefitType.IP)["Actual"].to_numpy(dtype=float)
    ip_base = ae_by_year(baseline, BenefitType.IP)["Actual"].to_numpy(dtype=float)
    add_expected_check(checks, result, baseline, "volatility")

    c = Check("volatility_mean_unchanged")
    base_total = int(ip_base.sum())
    # Totals are ~Poisson(target) in each run, so allow the sampling-noise
    # band (5 sigma of the baseline total) instead of exact equality.
    tol = 5 * math.sqrt(max(base_total, 1.0))
    if abs(int(ip_now.sum()) - base_total) <= tol:
        c.ok(f"total IP claims unchanged within noise ({int(ip_now.sum())} vs {base_total})")
    else:
        c.fail(
            f"IP totals differ beyond Poisson noise: {int(ip_now.sum())} vs {base_total} "
            f"(band {tol:.0f})"
        )
    checks.append(c)

    c = Check("volatility_year_variance_increased")
    var_now, var_base = float(np.var(ip_now)), float(np.var(ip_base))
    if var_now > 1.5 * var_base:
        c.ok(f"var(annual IP claims) {var_base:.0f} -> {var_now:.0f}")
    else:
        c.fail(f"var(annual IP claims) {var_base:.0f} -> {var_now:.0f}, not clearly higher")
    checks.append(c)

    c = Check("volatility_overall_ae_still_near_one")
    ip_table = result.ae[BenefitType.IP]
    ae = float(ip_table["Actual"].sum() / ip_table["Expected"].sum())
    if 0.95 <= ae <= 1.05:
        c.ok(f"IP overall A/E = {ae:.4f} (within [0.95, 1.05])")
    else:
        c.fail(f"IP overall A/E = {ae:.4f} outside [0.95, 1.05]")
    checks.append(c)

    for benefit in (BenefitType.DEATH, BenefitType.CI, BenefitType.TPD):
        ae_b = float(result.ae[benefit]["Actual"].sum() / result.ae[benefit]["Expected"].sum())
        c = Check(f"volatility_other_benefit_ae_{benefit.value.lower()}")
        if 0.9 <= ae_b <= 1.1:
            c.ok(f"{benefit.value} overall A/E = {ae_b:.4f} (within [0.9, 1.1])")
        else:
            c.fail(f"{benefit.value} overall A/E = {ae_b:.4f} outside [0.9, 1.1]")
        checks.append(c)
    return checks


def check_ip_recovery(result: PipelineResult, baseline: PipelineResult) -> list[Check]:
    checks: list[Check] = []
    ip_now = result.store.claims(BenefitType.IP)
    ip_base = baseline.store.claims(BenefitType.IP)
    add_expected_check(checks, result, baseline, "recovery")

    c = Check("termination_assumed_rates_unchanged")
    if assumed_rates_identical(result, baseline):
        c.ok("IP termination AssumedRate (denominator) unchanged; observed recovery moved")
    else:
        c.fail("IP termination assumed rates changed — recovery knob leaked into Layer B")
    checks.append(c)

    mh_mask = ip_now["primary_diagnosis_category"] == DiagnosisCategory.MENTAL_HEALTH.value
    other_mask = ~mh_mask

    c = Check("recovery_mh_shorter_durations")
    dur_now = float(ip_now.loc[mh_mask, "claim_duration_months"].mean())
    dur_base = float(ip_base.loc[mh_mask, "claim_duration_months"].mean())
    if dur_now < 0.85 * dur_base:
        c.ok(f"MH mean duration {dur_base:.1f} -> {dur_now:.1f} months")
    else:
        c.fail(f"MH mean duration {dur_base:.1f} -> {dur_now:.1f}, not clearly shorter")
    checks.append(c)

    c = Check("recovery_mh_higher_recovery_rate")
    rec_now = float(ip_now.loc[mh_mask, "is_recovered"].mean())
    rec_base = float(ip_base.loc[mh_mask, "is_recovered"].mean())
    if rec_now > rec_base + 0.05:
        c.ok(f"MH recovery rate {rec_base:.3f} -> {rec_now:.3f}")
    else:
        c.fail(f"MH recovery rate {rec_base:.3f} -> {rec_now:.3f}, not clearly higher")
    checks.append(c)

    c = Check("recovery_other_diagnoses_unchanged")
    cols = ["is_recovered", "termination_reason", "claim_duration_months", "months_paid"]
    same = (
        ip_base.loc[other_mask, cols]
        .reset_index(drop=True)
        .equals(ip_now.loc[other_mask, cols].reset_index(drop=True))
    )
    if same:
        c.ok("non-MH IP termination columns bit-identical to baseline")
    else:
        c.fail("non-MH IP termination columns differ unexpectedly")
    checks.append(c)

    c = Check("recovery_ip_claims_unchanged")
    id_cols = ["claim_id", "policy_id", "claim_onset_date", "attained_age_at_onset"]
    same_ids = (
        ip_base[id_cols].reset_index(drop=True).equals(ip_now[id_cols].reset_index(drop=True))
    )
    if same_ids:
        c.ok("IP claim identities/onsets identical (recovery affects termination only)")
    else:
        c.fail("IP claim identities differ unexpectedly")
    checks.append(c)

    term = result.termination_ae[BenefitType.IP]
    c = Check("recovery_termination_ae_mh_elevated")
    mh_term = term[term["Diagnosis"] == DiagnosisCategory.MENTAL_HEALTH.value]
    if not mh_term.empty:
        tae = overall_termination_ae(mh_term)
        if tae > 1.5:
            c.ok(f"MH termination A/E = {tae:.4f} (> 1.5; factor applied is 2.0)")
        else:
            c.fail(f"MH termination A/E = {tae:.4f}, expected > 1.5")
    else:
        c.fail("no MH cells in termination A/E table")
    checks.append(c)

    c = Check("recovery_termination_ae_others_near_one")
    others_term = term[term["Diagnosis"] != DiagnosisCategory.MENTAL_HEALTH.value]
    if not others_term.empty:
        tae = overall_termination_ae(others_term)
        if 0.85 <= tae <= 1.15:
            c.ok(f"non-MH termination A/E = {tae:.4f} (within [0.85, 1.15])")
        else:
            c.fail(f"non-MH termination A/E = {tae:.4f} outside [0.85, 1.15]")
    else:
        c.fail("no non-MH cells in termination A/E table")
    checks.append(c)

    c = Check("recovery_incidence_ae_unchanged")
    inc_table = result.ae[BenefitType.IP]
    inc_ae = float(inc_table["Actual"].sum() / inc_table["Expected"].sum())
    if len(ip_now) == len(ip_base) and 0.95 <= inc_ae <= 1.05:
        c.ok(f"IP incidence A/E = {inc_ae:.4f} (termination control does not touch incidence)")
    else:
        c.fail(f"IP claim count/A/E changed unexpectedly ({len(ip_now)} vs {len(ip_base)})")
    checks.append(c)
    return checks


def check_noop(result: PipelineResult, baseline: PipelineResult) -> list[Check]:
    checks: list[Check] = []
    for benefit in BenefitType:
        c = Check(f"noop_claims_identical_{benefit.value.lower()}")
        if result.store.claims(benefit).equals(baseline.store.claims(benefit)):
            c.ok(f"{benefit.value} claims bit-identical to baseline with neutral controls")
        else:
            c.fail(f"{benefit.value} claims differ from baseline under neutral controls")
        checks.append(c)
    c = Check("noop_exposure_identical")
    if result.store.exposure.equals(baseline.store.exposure):
        c.ok("exposure bit-identical to baseline")
    else:
        c.fail("exposure differs from baseline under neutral controls")
    checks.append(c)

    c = Check("noop_termination_ae_identical_ip")
    if result.termination_ae[BenefitType.IP].equals(baseline.termination_ae[BenefitType.IP]):
        c.ok("IP termination A/E table bit-identical to baseline")
    else:
        c.fail("IP termination A/E differs under neutral controls")
    checks.append(c)
    return checks


def main() -> int:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)

    scenarios: list[tuple[str, Assumptions]] = [
        ("baseline", Assumptions()),
        (
            "drift_death_up_2018_2024",
            Assumptions(
                drift=[
                    DriftSegment(
                        benefit=BenefitType.DEATH,
                        start_date=date(2018, 1, 1),
                        end_date=FULL_PERIOD_END,
                        slope_per_year=0.15,
                    )
                ]
            ),
        ),
        (
            "shock_covid_2020_2022",
            Assumptions(
                shocks=[
                    ShockSegment(
                        name="covid",
                        start_date=date(2020, 1, 1),
                        end_date=date(2022, 12, 31),
                        factors={BenefitType.DEATH: 1.5},
                    )
                ]
            ),
        ),
        (
            "volatility_ip_sigma_03",
            Assumptions(
                volatility=[
                    VolatilitySegment(
                        benefit=BenefitType.IP,
                        start_date=FULL_PERIOD_START,
                        end_date=FULL_PERIOD_END,
                        sigma=0.3,
                    )
                ]
            ),
        ),
        (
            "ip_recovery_mental_health_x2",
            Assumptions(
                ip_recovery=[
                    RecoverySegment(
                        start_date=FULL_PERIOD_START,
                        end_date=FULL_PERIOD_END,
                        factors={DiagnosisCategory.MENTAL_HEALTH: 2.0},
                    )
                ]
            ),
        ),
        (
            "noop_neutral_controls",
            Assumptions(
                drift=[
                    DriftSegment(
                        start_date=FULL_PERIOD_START,
                        end_date=FULL_PERIOD_END,
                        slope_per_year=0.0,
                    )
                ],
                volatility=[
                    VolatilitySegment(
                        start_date=FULL_PERIOD_START,
                        end_date=FULL_PERIOD_END,
                        sigma=0.0,
                    )
                ],
                shocks=[
                    ShockSegment(
                        name="neutral",
                        start_date=FULL_PERIOD_START,
                        end_date=FULL_PERIOD_END,
                        factors={BenefitType.DEATH: 1.0},
                    )
                ],
                ip_recovery=[
                    RecoverySegment(
                        start_date=FULL_PERIOD_START,
                        end_date=FULL_PERIOD_END,
                        factors={DiagnosisCategory.MENTAL_HEALTH: 1.0},
                    )
                ],
            ),
        ),
    ]

    results: dict[str, PipelineResult] = {}
    report: list[dict] = []
    all_checks: list[Check] = []

    for name, assumptions in scenarios:
        print(f"== {name} ==")
        result, out_dir = run_scenario(name, assumptions)
        results[name] = result
        if name == "baseline":
            checks = check_baseline(result)
        elif name == "drift_death_up_2018_2024":
            checks = check_drift(result, results["baseline"])
        elif name == "shock_covid_2020_2022":
            checks = check_shock(result, results["baseline"])
        elif name == "volatility_ip_sigma_03":
            checks = check_volatility(result, results["baseline"])
        elif name == "ip_recovery_mental_health_x2":
            checks = check_ip_recovery(result, results["baseline"])
        else:
            checks = check_noop(result, results["baseline"])

        all_checks.extend(checks)
        for c in checks:
            print(f"   [{'PASS' if c.passed else 'FAIL'}] {c.name}: {c.detail}")
        report.append(
            {
                "scenario": name,
                "fingerprint": assumptions.fingerprint(),
                "summary": result.summary,
                "artifacts_dir": str(out_dir.relative_to(ROOT)),
                "checks": [
                    {"name": c.name, "passed": c.passed, "detail": c.detail} for c in checks
                ],
            }
        )

    summary_path = OUT_ROOT / "scenario_summary.json"
    payload = {
        "seed": 42,
        "n_policies": int(len(results["baseline"].store.exposure)),
        "all_passed": all(c.passed for c in all_checks),
        "scenarios": report,
    }
    summary_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    n_pass = sum(1 for c in all_checks if c.passed)
    print(f"\n{n_pass}/{len(all_checks)} checks passed. Summary: {summary_path}")
    return 0 if payload["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
