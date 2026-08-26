"""Investigate the two rate layers for reasonableness and document the factors.

Produces graphs and a machine-readable checks summary for BOTH modular layers:

- **Layer A — base actual rates** (``BaseRates``): drive simulated ACTUALS only
  (incidence counts, diagnosis mix, specific diagnoses, IP recovery curves).
- **Layer B — actuarial assumptions** (``ActuarialAssumptions``): drive how
  EXPECTED is calculated and nothing else.

By default both layers are seeded from the same ported tables, so the graphs
overlay exactly; a ``--assumptions`` file lets you inspect a user-tuned pair and
see where the two layers diverge.

Every factor that differentiates rates is shown: age (incidence), gender,
occupation (multipliers + population weights), diagnosis mix, and IP
termination/recovery curves by diagnosis and duration month. Death, CI and TPD
have no termination model (they are single-event benefits).

Outputs land in ``artifacts/assumption_investigation/`` (PNGs + checks.json).

Usage:
    python scripts/investigate_assumption_tables.py [--assumptions FILE]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))  # noqa: E402 — allow running without pip install

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from experience.assumptions.io import load_assumptions  # noqa: E402
from experience.assumptions.model import Assumptions  # noqa: E402
from experience.domain.enums import BenefitType  # noqa: E402
from experience.rates.actuarial import ActuarialAssumptions  # noqa: E402
from experience.rates.base_rates import BaseRates  # noqa: E402

OUT = ROOT / "artifacts" / "assumption_investigation"
BENEFITS = list(BenefitType)


def check(name: str, ok: bool, detail: str) -> dict:
    print(f"   [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return {"name": name, "passed": ok, "detail": detail}


def _age_series(table: dict[int, float]) -> tuple[list[int], list[float]]:
    ages = sorted(table)
    return ages, [table[a] for a in ages]


def section1_incidence_by_age(
    base: BaseRates, act: ActuarialAssumptions, results: list[dict]
) -> None:
    print("== 1. Incidence rate by age (Layer A = base actual, Layer B = assumed) ==")
    fig, axes = plt.subplots(2, 2, figsize=(11, 8))
    for ax, b in zip(axes.ravel(), BENEFITS, strict=True):
        a_ages, a_rates = _age_series(base.incidence_age_tables[b])
        b_ages, b_rates = _age_series(act.expected_incidence_age_tables[b])
        ax.plot(a_ages, a_rates, marker="o", label="Layer A (base actual)")
        ax.plot(b_ages, b_rates, linestyle="--", marker="x", label="Layer B (assumed)")
        ax.set_title(f"{b.value} incidence (per 1,000) by age")
        ax.set_xlabel("Age")
        ax.set_ylabel("Rate / 1,000")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    fig.suptitle("Incidence rate by age: Layer A vs Layer B (coincide by default)")
    fig.tight_layout()
    fig.savefig(OUT / "incidence_age_curves.png", dpi=120)
    plt.close(fig)

    death = act.expected_incidence_age_tables[BenefitType.DEATH]
    d_ages = sorted(death)
    results.append(
        check(
            "death_age_strictly_increasing",
            all(death[d_ages[i + 1]] > death[d_ages[i]] for i in range(len(d_ages) - 1)),
            f"{death[d_ages[0]]} @ {d_ages[0]} -> {death[d_ages[-1]]} @ {d_ages[-1]}",
        )
    )
    ci = act.expected_incidence_age_tables[BenefitType.CI]
    ci_ages = [a for a in sorted(ci) if a <= 65]
    results.append(
        check(
            "ci_age_non_decreasing_to_65",
            all(ci[ci_ages[i + 1]] >= ci[ci_ages[i]] for i in range(len(ci_ages) - 1)),
            f"{ci[ci_ages[0]]} @ {ci_ages[0]} -> {ci[65]} @ 65 (plateau {ci[70]} @ 70)",
        )
    )
    tpd = act.expected_incidence_age_tables[BenefitType.TPD]
    t_ages = sorted(tpd)
    results.append(
        check(
            "tpd_age_strictly_increasing",
            all(tpd[t_ages[i + 1]] > tpd[t_ages[i]] for i in range(len(t_ages) - 1)),
            f"{tpd[t_ages[0]]} @ {t_ages[0]} -> {tpd[t_ages[-1]]} @ {t_ages[-1]}",
        )
    )
    ip = act.expected_incidence_age_tables[BenefitType.IP]
    ip_ages = sorted(ip)
    peak_age = max(ip, key=ip.get)
    pre_peak = [a for a in ip_ages if a <= peak_age]
    ip_shape = (
        all(ip[pre_peak[i + 1]] >= ip[pre_peak[i]] for i in range(len(pre_peak) - 1))
        and ip[70] < ip[peak_age]
    )
    results.append(
        check(
            "ip_age_rises_then_retirement_dip",
            ip_shape,
            f"rises to peak {ip[peak_age]} @ {peak_age}, falls to {ip[70]} @ 70",
        )
    )


def section2_gender_factors(
    base: BaseRates, act: ActuarialAssumptions, results: list[dict]
) -> None:
    print("== 2. Gender factors (female / male) ==")
    x = [b.value for b in BENEFITS]
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.bar(x, [base.gender_factors[b] for b in BENEFITS], color="steelblue", label="Layer A")
    ax.plot(x, [act.gender_factors[b] for b in BENEFITS], "kx", label="Layer B")
    ax.axhline(1.0, color="grey", linestyle="--")
    ax.set_ylim(0, 1.15)
    ax.set_title("Female / male incidence factor (Layer A = Layer B)")
    ax.set_ylabel("Factor")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "gender_factors.png", dpi=120)
    plt.close(fig)
    results.append(
        check(
            "gender_factors_below_one",
            all(0 < act.gender_factors[b] < 1 for b in BENEFITS),
            str({b.value: act.gender_factors[b] for b in BENEFITS}),
        )
    )


def section3_occupation(base: BaseRates, act: ActuarialAssumptions, results: list[dict]) -> None:
    print("== 3. Occupation multipliers + population weights ==")
    occs = list(base.occupation_classes)

    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    for ax, b in zip(axes.ravel(), BENEFITS, strict=True):
        vals = [base.occupation_classes[o].model_dump()[f"{b.value.lower()}_mult"] for o in occs]
        ax.bar(occs, vals, color="coral")
        ax.set_title(f"{b.value} occupation multiplier (Layer A)")
        ax.set_ylabel("Multiplier")
        ax.tick_params(axis="x", rotation=30)
        ax.grid(alpha=0.3, axis="y")
    fig.suptitle("Layer A: per-benefit occupation multipliers (White Collar = 1.0)")
    fig.tight_layout()
    fig.savefig(OUT / "occupation_multipliers.png", dpi=120)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.bar(occs, [base.occupation_classes[o].weight for o in occs], color="seagreen")
    ax.set_title("Layer A: population selection weight by occupation")
    ax.set_ylabel("Weight")
    ax.tick_params(axis="x", rotation=30)
    fig.tight_layout()
    fig.savefig(OUT / "occupation_weights.png", dpi=120)
    plt.close(fig)

    occ = base.occupation_classes
    order = [
        "Hazardous",
        "Heavy Manual",
        "Blue Collar",
        "Light Manual",
        "White Collar",
        "Professional",
    ]
    ok_death = all(
        occ[order[i]].death_mult > occ[order[i + 1]].death_mult for i in range(len(order) - 1)
    )
    ok_tpd = all(occ[order[i]].tpd_mult > occ[order[i + 1]].tpd_mult for i in range(len(order) - 1))
    results.append(
        check(
            "occupation_mortality_ordering",
            ok_death and ok_tpd,
            f"Death {occ['Hazardous'].death_mult}x -> {occ['Professional'].death_mult}x; "
            f"TPD {occ['Hazardous'].tpd_mult}x -> {occ['Professional'].tpd_mult}x",
        )
    )
    ip_inverted = (
        occ["Professional"].ip_mult > occ["White Collar"].ip_mult > occ["Homemaker"].ip_mult
    )
    results.append(
        check(
            "occupation_ip_stress_gradient",
            ip_inverted,
            f"Professional {occ['Professional'].ip_mult} > White Collar "
            f"{occ['White Collar'].ip_mult} > Homemaker {occ['Homemaker'].ip_mult} "
            "(intended: office/work stress drives income protection)",
        )
    )
    results.append(
        check(
            "occupation_weights_sum_to_one",
            abs(sum(occ[o].weight for o in occs) - 1.0) < 1e-9,
            f"sum={sum(occ[o].weight for o in occs)}",
        )
    )


def section4_diagnosis_mix(base: BaseRates, results: list[dict]) -> None:
    print("== 4. Diagnosis mix (Layer A: claim attribute assignment) ==")
    benefits = [BenefitType.CI, BenefitType.TPD, BenefitType.IP]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    for ax, b in zip(axes, benefits, strict=True):
        mix = base.diagnosis_mix[b]
        cats = [c.value for c in mix]
        weights = [spec.weight for spec in mix.values()]
        ax.bar(cats, weights, color="orchid")
        ax.set_title(f"{b.value} diagnosis mix (weights)")
        ax.set_ylabel("Weight")
        ax.tick_params(axis="x", rotation=40)
        ax.grid(alpha=0.3, axis="y")
    fig.suptitle("Layer A: diagnosis-category mix per benefit")
    fig.tight_layout()
    fig.savefig(OUT / "diagnosis_mix.png", dpi=120)
    plt.close(fig)

    for b in benefits:
        mix = base.diagnosis_mix[b]
        total = sum(spec.weight for spec in mix.values())
        results.append(
            check(
                f"diagnosis_weights_sum_to_one_{b.value.lower()}",
                abs(total - 1.0) < 1e-9,
                f"sum={total}",
            )
        )


def section5_ip_recovery(base: BaseRates, act: ActuarialAssumptions, results: list[dict]) -> None:
    print("== 5. IP termination (recovery) curves by diagnosis ==")
    curves = act.assumed_recovery_curves[BenefitType.IP]
    fig, ax = plt.subplots(figsize=(11, 5.5))
    for dx, curve in curves.items():
        ax.plot(range(len(curve)), curve, label=f"B: {dx.value}")
    for dx, curve in base.base_recovery_curves[BenefitType.IP].items():
        ax.plot(range(len(curve)), curve, linestyle="--", alpha=0.4, label=f"A: {dx.value}")
    # Phase boundaries
    for m, label in [(12, "Year 1"), (24, "Year 2"), (60, "Year 5")]:
        ax.axvline(m, color="grey", linestyle=":", alpha=0.5)
        ax.text(m + 1, ax.get_ylim()[1] * 0.95, label, fontsize=7, color="grey")
    ax.set_title(
        "IP monthly recovery/return-to-work rate by claim duration month — 30 years (A = B by default)"
    )
    ax.set_xlabel("Duration month (0-based)")
    ax.set_ylabel("Monthly recovery rate")
    ax.set_xlim(-2, 362)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, loc="upper right")
    fig.tight_layout()
    fig.savefig(OUT / "recovery_curves_ip.png", dpi=120)
    plt.close(fig)

    all_decreasing = all(all(c[i] >= c[i + 1] for i in range(len(c) - 1)) for c in curves.values())
    results.append(
        check(
            "ip_recovery_curves_non_increasing",
            all_decreasing,
            "all diagnosis curves decline with duration",
        )
    )
    fastest = max(curves, key=lambda d: curves[d][0])
    results.append(
        check(
            "ip_fastest_initial_recovery_is_injury",
            fastest.value == "Injury/Accident",
            f"Injury/Accident month-0 rate {curves[fastest][0]} is the highest "
            "(acute injuries resolve early)",
        )
    )
    slowest = min(curves, key=lambda d: curves[d][0])
    results.append(
        check(
            "ip_slowest_recovery",
            slowest.value == "Cancer",
            f"{slowest.value} month-0 rate {curves[slowest][0]} is the lowest (chronic illness)",
        )
    )

    # Only IP carries termination/recovery; Death/CI/TPD have no recovery curves.
    results.extend(
        check(
            f"no_termination_for_{benefit.value.lower()}",
            benefit not in act.assumed_recovery_curves,
            f"{benefit.value} has no assumed recovery curves (no termination model)",
        )
        for benefit in (BenefitType.DEATH, BenefitType.CI, BenefitType.TPD)
    )


def section6_layer_equality(
    base: BaseRates, act: ActuarialAssumptions, results: list[dict]
) -> None:
    print("== 6. Layer A vs Layer B (default equality) ==")
    from experience.rates.actuarial import actuarial_from_base

    equal = actuarial_from_base(base, calibrate_to_target=act.calibrate_to_target) == act
    results.append(
        check(
            "layers_equal_by_default",
            equal,
            "base actual rates == actuarial assumptions (so baseline A/E ~= 1.0)",
        )
    )


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--assumptions", type=Path, default=None)
    args = ap.parse_args()
    assumptions: Assumptions = (
        load_assumptions(args.assumptions) if args.assumptions else Assumptions()
    )

    base = assumptions.base_rates
    act = assumptions.actuarial_assumptions
    OUT.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []

    section1_incidence_by_age(base, act, results)
    section2_gender_factors(base, act, results)
    section3_occupation(base, act, results)
    section4_diagnosis_mix(base, results)
    section5_ip_recovery(base, act, results)
    section6_layer_equality(base, act, results)

    summary = {
        "assumptions_file": str(args.assumptions) if args.assumptions else "defaults",
        "fingerprint": assumptions.fingerprint(),
        "all_passed": all(r["passed"] for r in results),
        "checks": results,
    }
    (OUT / "checks.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    n_pass = sum(1 for r in results if r["passed"])
    print(f"\n{n_pass}/{len(results)} checks passed. Artifacts: {OUT}")
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
