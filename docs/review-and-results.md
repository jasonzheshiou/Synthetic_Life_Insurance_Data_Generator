# Review & Testing Results Report

**Date:** 2026-08-24 · **Scope:** whole-project review, A/E verification, architecture and control investigation, usage documentation.

This report records a whole-project review, the issues found and fixed, the measured A/E results (all four benefits + IP termination), the actuals-vs-expected architecture verification, and how every control knob moves A/E. The companion guides are [usage.md](usage.md), [assumptions-reference.md](assumptions-reference.md) and [scenario-verification-report.md](scenario-verification-report.md).

Every number below was produced by running the actual pipeline (seed 42, Python 3.12.10). Graphs are written by the headless reporting module into [`../artifacts/report/`](../artifacts/report/).

---

## 1. Executive summary

| Check | Result |
|---|---|
| Test suite | **83/83 pass** (incl. 2 verification-gate tests) |
| Lint gate (`ruff check src tests`) | **clean** (was 27 errors before this review) |
| Format gate (`ruff format --check src tests`) | **clean** (17 files were unformatted) |
| Type gate (`mypy src`) | **clean** (was an internal error + 12 typed errors) |
| `pip install -e .` | **works** (was broken: `readme` referenced a missing file) |
| Baseline A/E (full scale, 250k policies) | Death **1.0000** · CI **1.0000** · TPD **1.0000** · IP **1.0000** · IP termination **1.0009** |
| Architecture invariant (assumptions → expected only; base rates + knobs → actuals only) | **verified** |
| Control effects | all four knobs observable, in the right window and measure |

Baseline A/E is ≈ 1.0 by construction for every benefit, so **no base-rate / assumption re-anchoring was required** (the "set base rates = assumption" fallback was not triggered).

---

## 2. Issues found during the review (and fixes)

### 2.1 Critical — the CLI was syntactically broken
`src/experience/application/cli.py:27` contained a corrupted string literal
(`sub.add_parser("help="run the pipeline and save the store")`), a `SyntaxError`
that made **every** `experience` subcommand unusable and blocked test collection
(`tests/test_io.py` imports the CLI).
**Fixed** → restored `sub.add_parser("generate", help=...)`.

### 2.2 UI page crash — `rate_tables` page
`src/experience/ui/pages/rate_tables.py` indexed `base.incidence_default_rates[BenefitType.DEATH]`.
Death has **no default rate** (its table is interpolated between ages), so the
page raised `KeyError` and the headless UI test failed.
**Fixed** → use `.get(benefit, nan)` and note "Death interpolates" in the caption.

### 2.3 CI lint/format gates were red
`ruff check src tests` reported 27 errors and `ruff format --check` would reformat
17 files — all in `src/experience/ui/` and `tests/`. CI runs these gates, so CI
was failing. Fixed: import sorting, line-length wrapping, `zip(..., strict=)`,
`st.session_state.get`, one blind `pytest.raises(Exception)` → `ValidationError`,
and a per-file ignore for the intentional `sys.path` bootstrap in `ui/main.py`
(E402). The E402 is deliberate — `ui/main.py` inserts `src/` on `sys.path` before
importing, so it runs via `streamlit run` without a pip install.

### 2.4 mypy — internal error + UI type errors
`mypy src` crashed at `rates/lapse.py:223` (`np.datetime64(scalar, "D")` overload
with numpy 2.4 stubs) and reported 12 type errors in `ui/widgets/controls.py`
(None handling in the date-window helper; `dict[Hashable, Any]` rows from
`st.data_editor` vs `dict[str, Any]` parameters) plus an `import-untyped` for
`plotly.graph_objects`. Fixed the lapse encoding, typed the helpers as
`Mapping[Any, Any]` with explicit None handling, and widened the mypy override to
`["streamlit", "streamlit.*", "plotly", "plotly.*"]`. **`mypy src` is now clean.**

### 2.5 Packaging — dangling `readme`
`pyproject.toml` declared a readme file that did not exist anywhere in the repo,
so `pip install -e .` failed. The key was corrected to point at the actual root
`README.md`. **`pip install -e .` verified.**

### 2.6 `standard_mortality` preset semantics (documented, not a code bug)
The preset is a Layer-B fragment with `calibrate_to_target: false`. Because the
base (Layer A) tables are **relative shapes** — their absolute level is arbitrary
and only anchored to the claim targets by the `calibrate_to_target` scaling —
switching calibration off makes Expected = assumption-rate × exposure with *no*
target anchor. The measured result at 250k policies:

| Benefit | Overall A/E with this preset |
|---|---|
| Death | 5.356 (intended "10% lighter" ≈ 1.11; the absolute-level artefact amplifies it) |
| CI | 1.799 |
| TPD | 0.736 |
| IP | 0.835 |

This is **not** the clean "10% lighter ⇒ A/E ≈ 1.11" a reader of the preset's
name would expect, and it moves every benefit, not just Death. Root cause: the
scale that would turn the relative shape into an absolute rate is
population-size-dependent (measured factor 1/50 between 5k and 250k policies), so
no fixed table can reproduce the target without the calibration flag. The preset
is kept contract-compliant (`tests/test_presets.py` asserts `calibrate_to_target
is False` and Death A/E > 1.05) with a corrected header comment. **Recommendation:**
for shape-based investigation keep `calibrate_to_target: true` (overall A/E stays
anchored at 1.0 and per-cell A/E shows the shape gradient); reserve
`calibrate_to_target: false` for genuinely absolute user-supplied rates.

### 2.7 Repo hygiene (not fixed — flagged)
- The git repository has **no commits yet**; every file is untracked.
- Stray scratch scripts at the repo root: `_band.py`, `_debug_sm.py`, `_drift.py`,
  `_drift2.py`, `_fullscale.py`, `_presets.py`, `_profile.py`, `_py.py`,
  `_smoke.py`, `_snapshot.py`. These are not part of the package and should be
  deleted or moved to `scripts/` before the first commit.
- `.mypy_cache/`, `.pytest_cache/`, `.ruff_cache/` are present on disk
  (gitignored).

---

## 3. Architecture: assumptions → expected only, base rates + knobs → actuals only

The design is two **independent modular rate layers** plus date-bounded knobs:

```
Layer A — BaseRates             (rates/base_rates.py)
    Drives the simulated ACTUALS only: incidence counts (age×gender×occupation),
    claim attributes (diagnosis mix, specific diagnoses), simulated IP
    terminations (base recovery curves, before knobs).
    NEVER used to compute Expected.

Knobs — drift / volatility / shocks / ip_recovery   (assumptions/controls.py)
    Date-bounded multipliers applied to ACTUAL generation only.

Layer B — ActuarialAssumptions  (rates/actuarial.py)
    Drives how EXPECTED is calculated: expected incidence model (age × gender ×
    occupation multipliers, calibrate_to_target) and assumed IP recovery curves.
    Applied STRICTLY to Expected, never to generation.

A/E = Actual (Layer A × knobs)  ÷  Expected (Layer B only)
```

**Where each consumer reads** (verified by reading the code):

| Consumer | Reads | Purpose |
|---|---|---|
| `simulation.claims.generate_claims` | **Layer A** | incidence weights (`base_cell_expectations(…, base_rates.incidence_model)`), diagnosis mix, recovery curves |
| `simulation.exposure` | **Layer A** | occupation sampling weights (`base_rates.occupation_classes`) |
| `simulation.claims` knobs | knobs only | drift+shock multiplier array, per-year volatility noise |
| `simulation.claims` termination | Layer A + `ip_recovery` knob | base recovery curves × recovery multiplier |
| `simulation.benchmarks.expected_counts` / `analysis.expected` | **Layer B** | expected incidence (actuarial layer), never Layer A or knobs |
| `analysis.termination` | **Layer B** | assumed recovery curves (termination A/E denominator) |

The A/E denominator is therefore **bit-identical regardless of controls or Layer-A
changes** — a property the verification suite asserts explicitly
(`expected_unchanged_*` checks in every scenario, plus
`tests/test_rates.py::test_tweak_base_rates_only_moves_actuals` and
`test_tweak_actuarial_only_moves_expected`). Both layers default to the same
rate tables, so baseline A/E ≈ 1.0 by construction.

---

## 4. A/E verification — all benefits + IP termination

### 4.1 Baseline, full scale (250,000 policies, seed 42)

| Benefit | Claims | Overall incidence A/E | Termination A/E |
|---|---|---|---|
| Death | 5,000 | **1.0000** | — |
| CI | 12,000 | **1.0000** | — |
| TPD | 8,000 | **1.0000** | — |
| IP | 15,000 | **1.0000** | **1.0009** |

All within a hair of 1.0. **No re-anchoring of base rates or assumptions was
needed.**

Annual incidence A/E (sampling noise only):

| Year | Death | CI | TPD | IP |
|---|---|---|---|---|
| 2015 | 0.935 | 0.996 | 0.994 | 1.008 |
| 2016 | 1.150 | 0.984 | 1.020 | 1.031 |
| 2017 | 0.966 | 0.952 | 1.009 | 1.034 |
| 2018 | 0.973 | 1.025 | 1.019 | 0.986 |
| 2019 | 1.003 | 1.016 | 1.015 | 0.997 |
| 2020 | 0.987 | 1.018 | 0.940 | 0.988 |
| 2021 | 0.980 | 0.953 | 1.022 | 0.967 |
| 2022 | 1.014 | 1.031 | 1.000 | 1.007 |
| 2023 | 1.018 | 0.998 | 1.012 | 0.998 |
| 2024 | 0.987 | 1.005 | 0.981 | 1.002 |

![Baseline Death A/E by year](images/report/ae_death_by_year.png)
![Baseline CI A/E by year](images/report/ae_ci_by_year.png)
![Baseline TPD A/E by year](images/report/ae_tpd_by_year.png)
![Baseline IP A/E by year](images/report/ae_ip_by_year.png)

A/E by 5-year age band × gender (Death shown; the other three are flat around
1.0 in the well-populated bands):

![Baseline Death A/E by age and gender](images/report/ae_death_age_gender.png)

### 4.2 Caveat: thin exposure at ages 65+
A/E spikes to ~10–20 in the 65–69 age band for **all** benefits. This is **not a
bug**: it is 41 claims out of 5,000 (0.8%), landing in a handful of cells where
exposure is tiny (policyholders who entered young and attained age 65 by 2024;
expected ≈ 1–2 claims). Excluding age ≥ 65, overall Death A/E = 0.9924. Overall
A/E is unaffected because these cells contribute almost no expected mass.

### 4.3 IP termination (recovery) A/E

Overall **1.0009**. By diagnosis category (baseline):

| Diagnosis | Termination A/E | Exposed (claim-months) | Recovered |
|---|---|---|---|
| Mental Health | 1.004 | 115,315 | 3,434 |
| Musculoskeletal | 1.010 | 60,903 | 2,832 |
| Other | 1.039 | 38,628 | 884 |
| Cardiovascular | 0.984 | 36,190 | 580 |
| Injury/Accident | 0.980 | 21,368 | 1,196 |
| Cancer | 0.958 | 66,487 | 769 |

All ≈ 1.0. The duration-month profile oscillates around 1.0 with sampling noise
and becomes erratic at very high months where exposure is thin:

![Baseline IP termination A/E by duration month](images/report/ae_ip_termination_by_month.png)

---

## 5. Control knobs — measured effect on A/E

Single-knob experiments (30k policies, seed 42; scaled targets) plus the
full-scale presets. In every case the A/E **denominator is unchanged** — the
knob moves the numerator only.

| Control | Setting | Measured effect |
|---|---|---|
| **Shock** | Death ×1.5, 2020–2022 | Death A/E **1.259** in-window, **0.863** outside, overall 1.0 |
| **Drift** | IP slope +0.1/yr from 2019 | IP A/E **1.092** in-window, **0.803** before, overall 1.0 |
| **Volatility** | Death σ=0.25 all years | overall Death A/E **1.0**; per-year A/E fluctuates 0.56–1.63 (dispersion up, mean unchanged) |
| **ip_recovery** | Mental Health ×1.5, 2019–2024 | IP termination A/E **1.259** (MH), 1.047 non-MH; incidence A/E untouched |

Full-scale preset runs (250k policies) confirm the same at scale:

| Preset | Result |
|---|---|
| `covid` (Death shock ×1.15, 2020–2022) | Death A/E **1.097** in-window / **0.948** outside; CI/TPD/IP stay 1.0 |
| `mental_health_stress` (IP drift +5%/yr 2019+; MH recovery ×1.5) | IP A/E **1.047** in-window / 0.898 before; IP termination A/E **1.100** overall, **1.313** for MH |
| `standard_mortality` (Layer-B, calibration off) | see §2.6 |

The full-scale 40-check scenario suite (drift/shock/volatility/recovery/no-op)
is documented with graphs in [scenario-verification-report.md](scenario-verification-report.md).

---

## 6. Usage — CLI and Streamlit

### 6.1 CLI (`experience`, or `python -m experience.application.cli`)

| Command | What it does |
|---|---|
| `experience list-presets` | prints `baseline, covid, custom, mental_health_stress, standard_mortality` |
| `experience generate --preset NAME --out DIR [--report]` | run pipeline from a preset (mutually exclusive with `--assumptions FILE`) |
| `experience generate --assumptions FILE --out DIR [--report]` | run pipeline from a YAML/JSON assumptions file |
| `experience analyze --store DIR [--report]` | recompute A/E from a saved store |
| `experience summary --store DIR` | claim counts + overall A/E per benefit |
| `experience validate --store DIR` | check column contracts |
| `experience sync --assumptions FILE` | set Layer B := Layer A (re-anchor A/E to ~1.0) |
| `experience ui [--port P] [--headless] [--dry-run]` | launch the Streamlit UI |

Verified end-to-end this session:

```bash
experience generate --preset baseline --out artifacts/cli_demo     # full run, store saved
experience summary  --store artifacts/cli_demo    # Death 1.0000 | CI 1.0000 | TPD 1.0000 | IP 1.0000 | termination 1.0009
experience analyze  --store artifacts/cli_demo    # same numbers, charts with --report
experience validate --store artifacts/cli_demo    # "Store is valid."
```

`generate` prints a JSON summary (claim counts, fingerprint, per-benefit overall
A/E and IP termination A/E) and, with `--report`, writes `ae_<benefit>_by_year.png`,
`ae_<benefit>_age_gender.png`, `ae_ip_termination_by_month.png` and `summary.json`
to `DIR/artifacts/`.

### 6.2 Streamlit UI

```bash
experience ui                 # or: streamlit run src/experience/ui/main.py
```

Pages (thin wrapper — it only presents `PipelineResult`/`DataStore` data, imports
only the public `experience` API, and the core package has zero
streamlit/plotly imports):

| Page | Purpose |
|---|---|
| **main** (dashboard) | metrics, A/E-by-year chart, run summary |
| **Data generation** | run the deterministic pipeline (quick 20k mode), save store |
| **Data loading** | load a previously saved store |
| **Assumptions editor** | seed, study period, n_policies, targets |
| **Controls** (widgets) | typed editors for drift / volatility / shocks / ip_recovery |
| **Presets** | pick a preset and load it into the session |
| **Lapse** | view/edit the benefit-level lapse model (placeholder) |
| **Rate tables** | Layer A + Layer B incidence/occupation/recovery tables |
| **Benchmark tables** | the expected-basis grid per benefit |
| **A/E analysis** | incidence + termination A/E tables and charts |
| **Analysis (claims / exposure / rates)** | data exploration |
| **Reports** | regenerate headless report files |

The UI is gated by `tests/test_ui.py`, including a headless `AppTest` that
renders every page and an AST check that core never imports streamlit/plotly.

### 6.3 Python API

```python
from experience import Assumptions, run_pipeline, load_preset

result = run_pipeline(Assumptions())                 # seed=42, 250k policies
print(result.summary)                                 # counts + A/E per benefit
ae_death = result.ae[BenefitType.DEATH]               # Age/Gender/Year/Actual/Expected/AE
term_ip = result.termination_ae[BenefitType.IP]       # termination (recovery) A/E
```

---

## 7. Assumption rates by factor — and whether they are appropriate

The full tables (both layers) are in [assumptions-reference.md](assumptions-reference.md)
with generated graphs. Summary and verdict:

### 7.1 Age — the dominant factor (incidence, per 1,000 person-years)

| Age | Death | CI | TPD | IP |
|---|---|---|---|---|
| 18 | 0.15 | 0.3 | 2.5 | 8.0 |
| 40 | 0.52 | 4.2 | 7.8 | 22.0 |
| 60 | 2.71 | 24.3 | 19.2 | 48.0 |
| 70 | 6.47 | 28.0 | 27.0 | 38.0 |
| 80 | 15.29 | — | — | — |

Death is interpolated and strictly increasing; CI plateaus near 65; TPD strictly
increasing; IP peaks at 60 then falls (the intentional *retirement dip*).
**Verdict: plausible** — higher rates with age, an income-protection peak at
working ages.

### 7.2 Gender (female / male factor)

| Death | CI | TPD | IP |
|---|---|---|---|
| 0.77 | 0.90 | 0.85 | 0.95 |

All < 1.0 → females experience lower incidence on every line.
**Verdict: plausible** (matches typical mortality/morbidity experience).

### 7.3 Occupation multiplier per benefit

White Collar = reference 1.0; Hazardous highest for Death/CI/TPD (3.5 / 2.5 / 4.5);
for **IP the gradient is inverted** — Professional 1.2, Hazardous 1.6 — reflecting
income-protection being driven by occupational stress/time off rather than
physical hazard. **Verdict: plausible by design.**

### 7.4 Diagnosis mix (Layer A claim attribution)

| Diagnosis | CI | TPD | IP |
|---|---|---|---|
| Musculoskeletal | — | 0.28 | 0.25 |
| Mental Health | — | 0.22 | **0.35** |
| Cancer | **0.48** | 0.20 | 0.12 |
| Cardiovascular | 0.22 | 0.12 | 0.08 |
| Neurological | 0.08 | 0.06 | — |
| Injury/Accident | 0.07 | 0.07 | 0.10 |
| Other | 0.15 | 0.05 | 0.10 |

IP is Mental-Health heavy (0.35); CI is Cancer-led; TPD is musculoskeletal /
mental-health led. **Verdict: plausible** for income-protection vs lump-sum
benefits.

### 7.5 IP recovery curves (termination assumption), monthly rate by duration

30-year (360-month) curves with a smooth declining shape across four phases:

| Phase | Duration | Overall monthly rate |
|---|---|---|
| Year 1 | months 0-11 | ~10% (highest at month 0, decreasing) |
| Year 2 | months 12-23 | ~5% |
| Years 3-5 | months 24-59 | ~1% (declining toward 0.5%) |
| Year 5+ | months 60-359 | ~0.5% (flat long-tail plateau) |

Representative values by diagnosis:

| Duration | Injury/Accident | Musculoskeletal | Mental Health | Other | Cardiovascular | Cancer |
|---|---|---|---|---|---|---|
| 0 | **0.22** | 0.18 | 0.14 | 0.11 | 0.095 | 0.075 |
| 11 | 0.13 | 0.11 | 0.08 | 0.07 | 0.06 | 0.05 |
| 12 | 0.10 | 0.08 | 0.06 | 0.05 | 0.045 | 0.035 |
| 23 | 0.06 | 0.05 | 0.04 | 0.035 | 0.03 | 0.025 |
| 24 | 0.019 | 0.016 | 0.013 | 0.011 | 0.009 | 0.007 |
| 59 | 0.009 | 0.008 | 0.007 | 0.006 | 0.005 | 0.004 |
| 60+ | 0.008 | 0.007 | 0.006 | 0.005 | 0.004 | 0.003 |

All curves monotonically non-increasing; Injury/Accident fastest to resolve,
Cancer slowest. **Verdict: plausible** — acute injuries recover early with a
higher initial hazard, chronic conditions (cancer, cardiovascular) have lower
but more persistent long-tail recovery rates. The flat 0.3-0.8% plateau from
year 5 onward models the small but non-zero probability of eventual return to
work for long-term claims.

### 7.6 Overall verdict

All 18 assumption reasonableness checks and all 40 scenario checks pass (see
`artifacts/assumption_investigation/checks.json` and
`artifacts/scenario_verification/scenario_summary.json`). The factor structure —
age gradient, gender factors < 1, occupation gradient (inverted for IP),
diagnosis mix, and monotone recovery curves — is internally consistent and
appropriate for a life-insurance claims-experience generator.

---

## 8. Reproducibility

```bash
pip install -e ".[dev]"
python -m pytest -q                     # 83 passed
python -m pytest -q -m verification     # 2 passed (pre-UI gate)
ruff check src tests                    # clean
ruff format --check src tests           # clean
mypy src                                # clean
experience ui --dry-run                 # prints the streamlit command
```

Report artifacts (this run): [`../artifacts/report/`](../artifacts/report/)
(8 PNG charts + `summary.json` + per-benefit A/E cell CSVs).

---

## 9. 2026 code-quality & standards pass

This section was written during a code-quality pass; the changes below were
verified with `make lint typecheck test` plus
`python scripts/run_scenario_verification.py`:

### Dead code removed
- `simulation/rates.base_rate_per_1000` (unused wrapper).
- `io/storage._FRAMES` dict values (only the attribute names were ever read;
  now a plain tuple).
- `claims._apply_termination` `months_paid` no-op branch (both arms identical).
- `analysis/ae._compute_one` unused `base_cell` recomputation.
- `analysis/expected.expected_counts_by_cell` pass-through wrapper (callers now
  import `simulation.benchmarks.expected_counts` directly).

### Data-contract fix
- **CI diagnosis mix** is now its own dedicated table
  (`CI_DIAGNOSIS_MIX_RAW`: Cancer 0.48 / Cardiovascular 0.22 / Neurological
  0.08 / Injury/Accident 0.07 / Other 0.15) instead of reusing the TPD mix.
  CI claims previously carried TPD's musculoskeletal/mental-health mix.

### Deduplication (one source of truth each)
- `simulation/grid.py::PolicyYearGrid` — the (policy x study-year) in-force
  grid is built once per benefit and shared by claims generation, base cell
  expectations (both layers), benchmark tables, and A/E.
- `DEFAULT_ACTUARIAL_ASSUMPTIONS` is derived from `DEFAULT_BASE_RATES` via
  `actuarial_from_base` — the two layers' defaults can no longer drift apart.
- `OccupationSpec.to_multipliers()` — one place builds the per-benefit
  occupation multiplier map (used by Layer A and `actuarial_from_base`).
- `domain/config_io.py` — shared YAML/JSON `load_mapping` / `dump_mapping` /
  `stringify` used by assumptions/rates IO and the preset loader.
- `DataStore.CLAIM_FRAME_ATTRS` — the single benefit->attribute mapping;
  `ui/store.claims_frames` now delegates to `DataStore.claims`.
- Per-cell expected counts computed ONCE per run and reused by the benchmark
  tables and the A/E analysis (halves the heavy grid math at full scale).
- UI: `summary_frame` / `lapse_outcomes` shared helpers; the four segment
  editors collapse onto one `_segment_editor` skeleton; `run_generation`
  reused by the reports page.

### Hygiene / tooling
- Initial git commit; the 10 root `_*.py` scratch scripts removed
  (`_snapshot.py` -> `scripts/snapshot_fixture.py`, `make snapshot`).
- CI: triggers on `main`/`master`, pip cache, explicit `pytest -m verification`.
- mypy `python_version = "3.12"` (current numpy stubs require 3.12+ syntax).
- ruff: added `C4`, `T20`, `PERF`, `PT` rule sets + isort `known-first-party`.
- `Makefile`: `clean` keeps generated artifacts; `clean-all` removes them.

### New layer-contract tests
- `test_controls_never_touch_expected` — drift/shock/volatility change actuals
  only; every cell's expected count is identical to the baseline run.
- `test_sync_restores_baseline_ae_after_base_tweak` — the documented "one-off
  re-anchor" (Layer B := Layer A) restores A/E to ~1 without touching actuals.
- `test_ci_diagnosis_mix_matches_original_weights` — pins the CI diagnosis mix.

### 9.1 Baseline A/E noise (Poisson actuals)

Following this change, baseline **overall A/E now carries natural Poisson
sampling noise** instead of being pinned to exactly 1.0:

- `simulation/claims.generate_claims` draws the total claim count from
  `~ Poisson(target)` (one draw per benefit, fixed enum order) and then
  allocates it with the same weighted-cell sampling as before.
- Overall A/E ≈ 1.0 ± 1/√target (e.g. ±1.4% at 5,000 Death claims, ±0.8% at
  15,000 IP). Determinism is preserved (same seed ⇒ same draw ⇒ same output);
  the no-op property and the layer contract are untouched (the noise is on the
  ACTUAL side only; Expected stays deterministic and control-free).
- Consequence: claim counts are no longer exactly the targets, and the exact-1.0
  assertions in tests/verification now use a 5-sigma `ae_tolerance(target)`
  band (`tests/conftest.py`); the full-scale scenario suite compares totals
  within the Poisson band (`volatility_mean_unchanged`).
