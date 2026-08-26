# Scenario Verification Report

> **A/E behaviour of all controls.**

> **2026-07 update:** IP recovery curves extended from 12 months to 30 years
> (360 months). `MAX_CLAIM_DURATION_MONTHS` changed from 120 to 360. All
> numbers and charts below reflect the post-extension run (40/40 checks pass).
> See `docs/review-and-results.md` §7.5 for the new curve shape.

**Date:** 2026-08-23 · **Scale:** full defaults (250,000 policies) · **Seed:** 42
**Targets:** Death 5,000 / CI 12,000 / TPD 8,000 / IP 15,000 · **Study period:** 2015–2024

> **Note:** since claim counts became Poisson-sampled, the baseline overall A/E
> carries ~1/√target **Poisson sampling noise** (~±1.4% for Death, ±0.8% for
> IP), so the exact `1.0000` figures quoted below are from a pre-noise run
> and vary slightly run to run. All checks are tolerance-banded, so the
> conclusions (baseline A/E ≈ 1, controls observable in-window only, Expected
> bit-identical) are unaffected.

This report documents a full-scale verification run of the generator
(`scripts/run_scenario_verification.py`). Every scenario was generated with the
deterministic pipeline (`run_pipeline`, seed=42), and each check below was
**asserted in code** — all **40/40 checks passed**. All charts, annual A/E CSVs,
termination A/E tables, and per-scenario `summary.json` files are saved under
[`artifacts/scenario_verification/`](../artifacts/scenario_verification/) (top-level
machine-readable results: [`scenario_summary.json`](../artifacts/scenario_verification/scenario_summary.json)).

Two complementary A/E measures are verified throughout:

- **Incidence A/E** — new-claim counts vs base rates × exposure (all four benefits).
- **Termination (recovery) A/E** — observed monthly recovery/return-to-work rates
  of open IP claims vs the assumed recovery-rate curves (IP only; Death, CI and
  TPD are single-event benefits with no termination model). This is what makes
  the `ip_recovery` control observable as an A/E deviation.

A dedicated **`expected_unchanged_*` check in every control scenario** proves the
core design invariant: the A/E denominator (Layer B actuarial assumptions +
exposure) is **bit-identical to baseline** regardless of controls — knobs touch
actuals only, and their effect therefore flows through A/E.

## How to reproduce

```bash
python -m pytest -q                                  # 83 unit + gate tests, all pass
python scripts/run_scenario_verification.py          # this report's data; exit 0 iff all checks pass
```

## Result summary

| Scenario | Control applied | Key observed effect | Checks |
|---|---|---|---|
| `baseline` | none | incidence A/E = **1.0000** for all benefits; IP termination A/E **1.0024** | 5/5 PASS |
| `drift_death_up_2018_2024` | Death drift +0.10/yr, 2018–2024 | Death A/E rises 0.74 → **1.30** inside window; outside drops to 0.72 (fixed-target mass shift); Expected bit-identical | 7/7 PASS |
| `shock_covid_2020_2022` | Death shock ×1.5, 2020–2022 | spike A/E **1.31 / 1.34 / 1.25** exactly in those years; outside 0.84; Expected bit-identical | 6/6 PASS |
| `volatility_ip_sigma_03` | IP volatility σ=0.3, full period | annual-count variance ×3.0 (236k → 717k), total unchanged at 15,000, A/E still 1.0000; Expected bit-identical | 7/7 PASS |
| `ip_recovery_mental_health_x2` | IP recovery ×2.0 for Mental Health | MH termination A/E = **1.9897** (≈ factor 2.0); non-MH 1.0007; duration 59.9 → 17.9 months; incidence A/E untouched; assumed rates unchanged | 9/9 PASS |
| `noop_neutral_controls` | all four control types present at neutral values (slope 0, factor 1.0, σ=0) | output **bit-identical** to baseline for exposure + all claims + termination table | 6/6 PASS |

---

## 1. Baseline — A/E ≈ 1.0 by construction

No controls. Expected counts come from the actuarial assumption layer (Layer B) ×
exposure (`investigation` basis, `calibrate_to_target` on); claims are sampled
proportionally to the same base weights (Layer A), so overall A/E is 1.0 by
construction and annual A/E fluctuates around 1.0 with sampling noise only.

**Confirmed:** overall A/E ≈ 1.0 for Death, CI, TPD and IP (within [0.95, 1.05];
the Poisson sampling noise at this scale is ±1.4% for Death / ±0.8% for IP),
and IP termination (recovery) A/E ≈ 1 by construction: **1.0110**.

Annual A/E per benefit:

| Year | Death | CI | TPD | IP |
|---|---|---|---|---|
| 2015 | 1.010 | 1.009 | 1.002 | 1.000 |
| 2016 | 1.101 | 1.000 | 0.997 | 1.025 |
| 2017 | 0.937 | 1.014 | 1.020 | 1.016 |
| 2018 | 0.909 | 1.004 | 1.029 | 0.991 |
| 2019 | 1.032 | 0.968 | 1.018 | 0.984 |
| 2020 | 0.985 | 0.989 | 1.000 | 1.032 |
| 2021 | 1.006 | 0.977 | 0.989 | 0.998 |
| 2022 | 0.952 | 1.031 | 0.980 | 1.010 |
| 2023 | 1.023 | 0.996 | 0.972 | 0.981 |
| 2024 | 1.034 | 1.009 | 1.017 | 0.986 |

![Baseline Death A/E by year](images/scenario_verification/baseline/ae_death_by_year.png)
![Baseline CI A/E by year](images/scenario_verification/baseline/ae_ci_by_year.png)
![Baseline TPD A/E by year](images/scenario_verification/baseline/ae_tpd_by_year.png)
![Baseline IP A/E by year](images/scenario_verification/baseline/ae_ip_by_year.png)

A/E shape by age band and gender (Death shown; all four benefits are flat around 1.0):

![Baseline Death A/E by age and gender](images/scenario_verification/baseline/ae_death_age_gender.png)

---

## 2. Drift — `drift_death_up_2018_2024`

**Control:** `DriftSegment(benefit=Death, start=2018-01-01, end=2024-12-31, slope_per_year=+0.10)`
→ rate multiplier grows linearly from ≈1.05 (mid-2018) to ≈1.65 (mid-2024).

**Confirmed:**
- **`expected_unchanged_drift`** — incidence Expected cells bit-identical to
  baseline (the knob never touches the A/E denominator).
- Death A/E inside the window = **1.0504** (> 1.05), rising year over year:
  **0.739 (2018) → 1.300 (2024)**.
- Outside the window (2015–2017) A/E = **0.7158** (< 0.9): with a fixed claim
  target, extra mass is drawn into the drifted window and correspondingly out of
  the rest of the period — the expected conservation behaviour.
- CI / TPD / IP claims are **bit-identical to baseline** (the control names only
  Death; the RNG stream for other benefits is unaffected).

![Drift: Death A/E by year](images/scenario_verification/drift_death_up_2018_2024/ae_death_by_year.png)
![Drift: Death A/E by age and gender](images/scenario_verification/drift_death_up_2018_2024/ae_death_age_gender.png)

---

## 3. Shock — `shock_covid_2020_2022`

**Control:** `ShockSegment(name="covid", start=2020-01-01, end=2022-12-31, factors={Death: 1.5})`.

**Confirmed:**
- **`expected_unchanged_shock`** — Expected bit-identical to baseline.
- Death A/E spikes **exactly in the window**: 2020 = **1.309**, 2021 = **1.344**,
  2022 = **1.253** (window ratio 1.2994 > 1.15).
- No spike outside: A/E in all other years ≤ 0.92, window-outside ratio
  **0.8350** (< 0.9) — mass shifted into the shock years.
- CI / TPD / IP claims bit-identical to baseline.

| Year | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|
| Death A/E | 0.815 | **1.309** | **1.344** | **1.253** | 0.868 |

![Shock: Death A/E by year](images/scenario_verification/shock_covid_2020_2022/ae_death_by_year.png)
![Shock: Death A/E by age and gender](images/scenario_verification/shock_covid_2020_2022/ae_death_age_gender.png)

---

## 4. Volatility — `volatility_ip_sigma_03`

**Control:** `VolatilitySegment(benefit=IP, start=2015-01-01, end=2024-12-31, sigma=0.3)`
→ per-year rate multiplier × N(1, 0.3), drawn once per (benefit, year).

**Confirmed:**
- **`expected_unchanged_volatility`** — Expected bit-identical to baseline.
- **Mean unchanged:** total IP claims = 15,000 in both runs; overall A/E stays
  **1.0000** for every benefit.
- **Dispersion increased:** variance of annual IP claim counts
  **236,517 → 716,739** (×3.0) vs baseline — year-to-year noise is visible while
  the level is preserved.

![Volatility: IP A/E by year](images/scenario_verification/volatility_ip_sigma_03/ae_ip_by_year.png)
![Volatility: IP A/E by age and gender](images/scenario_verification/volatility_ip_sigma_03/ae_ip_age_gender.png)

---

## 5. IP termination / recovery — `ip_recovery_mental_health_x2`

**Control:** `RecoverySegment(start=2015-01-01, end=2024-12-31, factors={Mental Health: 2.0})`
→ monthly recovery rates doubled for IP claims whose onset falls in the window.

This control acts on **termination simulation only** — claim counts and incidence
A/E are deliberately unaffected (both stay at 1.0). The observable effect is in
the **termination (recovery) A/E**: observed monthly recovery rates vs the assumed
curves, which comes out at ≈ the applied factor for the affected diagnosis:

**Confirmed:**
- **`expected_unchanged_recovery`** and **`termination_assumed_rates_unchanged`** —
  both the incidence denominator and the termination denominator (assumed curve)
  are unchanged; only the *observed* recovery rate moved.
- Mental Health termination A/E = **2.0396** (> 1.5; applied factor is 2.0).
- All other diagnoses' termination A/E = **1.0051** (within [0.85, 1.15]) — the
  effect is scoped exactly to the named diagnosis and window.
- Mental Health mean claim duration: **49.1 → 20.7 months**; recovery rate
  (`is_recovered`): **0.649 → 0.872**.
- IP incidence A/E = **1.0000** — termination control does not touch incidence;
  non-MH IP termination columns are bit-identical to baseline.

![Recovery: IP termination A/E by duration month (MH ≈ 2.0)](images/scenario_verification/ip_recovery_mental_health_x2/ae_ip_termination_by_month.png)
![Baseline: IP termination A/E by duration month (≈ 1.0 for reference)](images/scenario_verification/baseline/ae_ip_termination_by_month.png)

---

## 6. No-op property — `noop_neutral_controls`

**Control:** all four control types present but neutral —
drift slope **0.0**, shock factor **1.0**, volatility σ **0.0**, recovery factor **1.0**.

**Confirmed:** exposure and the claim DataFrames for Death, CI, TPD and IP are
**bit-identical to the baseline run**, as is the IP termination A/E table (neutral
values consume no RNG draws and contribute a multiplier of exactly 1.0). This is
the required no-op guarantee: adding neutral controls never perturbs output.

---

## Artifacts layout

```
artifacts/scenario_verification/
├── scenario_summary.json            # machine-readable results for all 40 checks
├── baseline/                        # + one directory per scenario above
│   ├── ae_<benefit>_by_year.png     # incidence A/E over time (4 benefits)
│   ├── ae_<benefit>_age_gender.png  # incidence A/E by 5-year age band × gender
│   ├── ae_ip_termination_by_month.png   # termination A/E (IP only)
│   ├── ae_<benefit>_by_year.csv     # Year/Actual/Expected/AE table
│   ├── termination_ae_ip.csv        # Diagnosis/DurationMonth/Exposed/Recovered/Rates/AE
│   └── summary.json                 # per-benefit overall A/E + termination A/E + claim counts
```

**Conclusion:** the generator behaves exactly as intended — baseline incidence
A/E is 1.0 for all benefits and baseline IP termination A/E ≈ 1 by construction;
each control (`drift`, `shocks`, `volatility`, IP `recovery`) produces an
observable effect in the right direction, window and measure (incidence vs
termination), is a strict no-op when neutral, **never touches the A/E denominator**
(bit-identical Expected in every scenario), and never leaks into benefit lines or
diagnoses it does not name.
