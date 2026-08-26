# HANDOVER — Remaining Work (Lapse model · Presets · Streamlit UI)

This file is the spec for the **three outstanding items** identified in
`HANDOVER.md` §5. It is self-contained: a fresh session should be able to
implement all three without re-reading the original project, because the ported
numbers are reproduced below.

Status: **implemented**. Lapse model (section 1), presets (section 2, including
the contract tests in `tests/test_presets.py`), and the Streamlit UI (section 3,
`src/experience/ui/` with CLI `ui` command and `tests/test_ui.py`) are all in.

1. **Lapse model** — **benefit-level** decrement in `exposure` (confirmed decision)
2. **Presets** (ready-made assumption files)
3. **Streamlit UI** (thin wrapper — confirmed decision)

---

## 1. Lapse model

### What it is

A "lapse" is a policyholder stopping premiums so a benefit line ends early. The
current `exposure.py` gives each policy an issue date and a fixed expiry (1–50
years) and counts the **full term** as person-years of exposure. A lapse model
adds an early-decrement so that exposure is realistic: some benefit lines drop
out before their term ends, which shrinks the person-years that feed both claim
generation (Layer A) and the A/E denominator (Layer B).

**Lapse is benefit-level, not policy-level.** Each of the four benefit lines
(Death / CI / TPD / IP) lapses *independently*, at its own rate, because the GLM
applies a per-benefit multiplier (Death 0.70, CI 0.90, TPD 1.00, IP 1.30). A
policy can therefore drop IP early while keeping Death to term. Consequence:
person-years of exposure become **benefit-specific** (IP, with the highest
multiplier, lapses fastest and has the shortest exposure; Death the longest).
Lapse is a **generation parameter** (part of exposure), not an actuarial
assumption — the same benefit-level exposure is used by both the actual and
expected sides, so A/E ≈ 1 is preserved.

### Ported numbers (from `pipeline/helpers/_lapse_rates.py`)

**GLM formula** (multiplicative), final rate clamped to `[0.01, 0.50]`:

```
LapseRate = BaseRate(duration) × Age × Gender × Occupation × Smoker
            × Channel × BenefitType × Super × PremiumType
```

**Base lapse rate tables** (per policy duration year, 0–15; floor beyond 15):

| Duration (yr) | Stepped | Level |
|---|---|---|
| 0 | 0.070 | 0.045 |
| 1 | 0.140 | 0.100 |
| 2 | 0.145 | 0.085 |
| 3 | 0.145 | 0.075 |
| 4 | 0.140 | 0.065 |
| 5 | 0.120 | 0.055 |
| 6 | 0.100 | 0.048 |
| 7 | 0.085 | 0.042 |
| 8 | 0.075 | 0.038 |
| 9 | 0.065 | 0.034 |
| 10 | 0.055 | 0.030 |
| 11 | 0.048 | 0.027 |
| 12 | 0.042 | 0.025 |
| 13 | 0.037 | 0.023 |
| 14 | 0.033 | 0.021 |
| 15 | 0.030 | 0.020 |

Floors (extrapolation > 15 yr): **Stepped 0.020, Level 0.015**.

**Multiplier tables** (each clamped to `[0.5, 2.5]`, final rate to `[0.01, 0.50]`):

| Age | Mult | Gender | Mult | Smoker | Mult |
|---|---|---|---|---|---|
| 18–25 | 1.15 | Male | 1.00 | Non-Smoker | 1.00 |
| 26–35 | 1.00 | Female | 0.90 | Ex-Smoker | 0.95 |
| 36–45 | 0.90 | | | Smoker | 1.10 |
| 46–55 | 0.85 | | | | |
| 56–65 | 0.95 | | | | |
| 66+ | 1.10 | | | | |

| Channel | Mult | Benefit | Mult | Super | Mult | Premium | Mult |
|---|---|---|---|---|---|---|---|
| Super Default | 0.50 | Death | 0.70 | Yes | 0.55 | Stepped | 1.00 |
| Super Voluntary | 0.70 | CI | 0.90 | No | 1.00 | Level | 0.65 |
| Retail Advised | 1.00 | TPD | 1.00 | | | | |
| Direct | 1.10 | IP | 1.30 | | | | |

| Occupation (lapse bucket) | Mult |
|---|---|
| "1" | 0.80 |
| "2-3" | 0.90 |
| "4-5" | 1.00 |
| "6-7" | 1.15 |

**Simulation rules** (original `simulate_lapse_annual`):
- Iterate policy-year by policy-year; per year compute the GLM rate and draw a
  uniform; lapse if draw < rate, on a uniform day within the year.
- **30-day cooling-off period** from issue/study-start (no lapse possible).
- Lapsed exposure is trimmed: exposure counts only up to `lapse_date`.

### Re-architecture decisions (do NOT copy the original literally)

The original is row-wise (`iterrows`) and string-keyed. Rebuild vectorised and
typed, consistent with the rest of the package:

1. **New module `experience/rates/lapse.py`** — a frozen pydantic `LapseModel`
   holding `base_rates_stepped`, `base_rates_level`, `floors`, and the eight
   multiplier maps, plus a `DEFAULT_LAPSE_MODEL` seeded from the tables above.
   Add `lapse: LapseModel` to `Assumptions` (default `DEFAULT_LAPSE_MODEL`).
2. **New exposure columns** (also add to `ExposureRecord` in `schemas.py`):
   - policy-level (shared): `premium_type` (`"Stepped"`/`"Level"`), `inside_super`
     (bool) — these are attributes of the policy, used by all four benefit lines.
   - benefit-level (nullable dates): `death_lapse_date`, `ci_lapse_date`,
     `tpd_lapse_date`, `ip_lapse_date`. A `None` means "never lapsed before term
     end". Lapse only applies to benefits the policy actually carries
     (`has_<benefit>`); a benefit the policy does not carry gets `None`.
   - Note `distribution_channel`, `smoker_status`, `gender`, `occupation_class`
     already exist.
3. **Mapping our occupation classes → lapse buckets** (locked):
   `Professional`→"1" (0.80); `White Collar`→"2-3" (0.90); `Homemaker`→"2-3"
   (0.90); `Light Manual`→"4-5" (1.00); `Blue Collar`→"4-5" (1.00); `Heavy
   Manual`→"6-7" (1.15); `Hazardous`→"6-7" (1.15). Monotone persistence gradient
   (most stable → least lapse).
4. **Benefit-type multiplier is KEPT and applied per benefit.** Each benefit line
   is simulated independently: `lapse_rate(benefit) = BaseRate(duration) × age ×
   gender × occupation × smoker × channel × super × premium × benefit_mult`, with
   `benefit_mult` = Death 0.70 / CI 0.90 / TPD 1.00 / IP 1.30. The four lapse
   draws share the same `BaseRate(duration)` and policy-level multipliers; only
   the benefit multiplier differs, so a single policy yields four correlated-but-
   distinct lapse dates (IP earliest on average, Death latest).
5. **Vectorise the annual loop** with numpy (no `iterrows`, no per-row
   `rng.random()`): for the whole population, compute per-(policy, benefit,
   year) rates and draw lapses in one pass, threading the **single RNG stream**
   (determinism contract). Lapse draws must run **after** issue/expiry and
   **before** benefit attachment, in a fixed order (exposure demographics →
   policy dates → lapse → benefit attachment → sums insured), and the per-benefit
   order must be fixed (Death → CI → TPD → IP, matching `BenefitType` order).
6. **`generate_exposure`** computes one lapse date per benefit. A benefit's
   *effective* expiry is `min(policy_expiry_date, <benefit>_lapse_date)`.
   `policy_expiry_date` remains the contractual term end (upper bound); the four
   lapse dates cap each line. Do **not** collapse lapse into a single date.
7. **Consumers must switch to benefit-level expiry** (this is the key change):
   - `simulation/rates.base_cell_expectations(benefit, …)` currently reads
     `exposure["policy_expiry_date"]` — change it to the benefit's effective
     expiry `min(policy_expiry_date, <benefit>_lapse_date)` so person-years are
     benefit-specific.
   - `simulation/benchmarks._build_one` recomputes the in-force grid from
     `policy_expiry_date` — apply the same per-benefit cap.
   - `simulation/claims.generate_claims` uses `expiry` to bound onset windows —
     use the benefit's effective expiry there too.
   Because both the actual side and the expected side read the **same**
   benefit-level exposure, A/E ≈ 1 is preserved; the per-benefit exposure
   ordering (IP shortest → Death longest) is observable in person-years.
8. **Cooling-off**: skip the first 30 days after `max(issue, study_start)` per
   benefit line (no lapse in the cooling-off window).

### Tests to add

- Determinism: same seed ⇒ identical exposure (lapse included).
- No-lapse (`lapse=None` or all rates 0) reproduces the current exposure
  bit-for-bit (regression guard).
- **Benefit-level ordering**: person-years(exposure) ordered IP < TPD < CI <
  Death, matching the benefit multipliers (1.30 > 1.00 > 0.90 > 0.70), i.e.
  higher multiplier ⇒ more lapse ⇒ shorter exposure.
- Lapsed exposure ≤ no-lapse exposure, per benefit.
- A/E still ≈ 1.0 with lapse on (each benefit's actual and expected share the
  same benefit-level exposure).
- Column contract: `ExposureRecord` round-trips with the new fields.

---

## 2. Presets

### What it is

Ready-made assumption files so a low-skill user can pick a scenario instead of
authoring YAML. Controls are currently written inline; presets are a data
directory of full `Assumptions` YAML files plus a loader.

### Spec

1. **Directory `presets/` at repo root** (data, not code), with:
   - `presets/baseline.yaml` — `Assumptions()` with all controls empty.
   - `presets/covid.yaml` — one `shocks` segment `2020-01-01→2022-12-31`,
     `factors: {Death: 1.15}` (matches the documented 2020–2022 death uplift).
   - `presets/mental_health_stress.yaml` — a Mental-Health drift and/or an
     `ip_recovery` Mental Health factor over a window.
   - `presets/custom.yaml` — commented template showing every field with
     defaults (the "author your own" starting point).
   - `presets/expected/standard_mortality.yaml` — a Layer B
     `ActuarialAssumptions` block that **deliberately differs** from Layer A
     (e.g. Death rates ~10% lighter), so A/E visibly deviates from 1.0 — the
     "investigation" use case.
2. **Loader** `experience/presets.py`:
   `load_preset(name: str) -> Assumptions` resolving `presets/<name>.yaml` via
   `experience.assumptions.io.load_assumptions`. Register names in a small dict
   (no importlib discovery). Each preset file is a **complete** `Assumptions`
   YAML (validated on load; invalid file → `ConfigurationError`).
3. **CLI**: add `experience generate --preset covid --out DIR` (mutually
   exclusive with `--assumptions`), and `experience list-presets`.
4. Presets must remain valid after the lapse model lands (they may carry a
   `lapse:` block or omit it to inherit the default).

### Tests to add

- Each preset loads and `check_consistency()` passes.
- `covid.yaml` reproduces a Death A/E spike in 2020–2022 (reuse the shock checks).
- `standard_mortality.yaml` (as Layer B) yields Death A/E ≠ 1 in the expected
  direction while actuals are unchanged (Layer A untouched).

---

## 3. Streamlit UI (confirmed decision)

**Decision:** keep Streamlit, but architect it as a **thin wrapper** over the
Python application. The UI must **only present data that the application returns**
— no logic, no recomputation, no rate/A-E math in the UI layer.

### Hard rules (enforce with `ruff` import bans)

- `ui/` imports **only** the public API of `src/experience`
  (`Assumptions`, `run_pipeline`, `PipelineResult`, `DataStore`, `save_store`,
  `load_store`, `compute_ae`, `compute_termination_ae`, `load_preset`,
  `ExperienceError`).
- `src/experience/` must **never** import `streamlit`/`plotly` (already true —
  keep it that way; add a ruff rule/import-linter check to CI).
- No control-resolution, no rate tables, no A/E math in `ui/`. Every number
  shown comes from `result.summary`, `result.ae`, `result.termination_ae`, or
  `store` DataFrames.

### Structure

```
ui/
├── app.py              # entry point (streamlit run ui/app.py), page router
├── pages/
│   ├── assumptions.py  # seed, study period, n_policies, targets, expected_basis
│   ├── controls.py     # drift / volatility / shocks / ip_recovery (date ranges)
│   ├── presets.py      # pick a preset (load_preset) and load it into state
│   ├── generate.py     # run_pipeline + save_store + CSV download
│   └── results.py      # A/E tables + charts (reuse application.report data structures)
└── state.py            # helpers: load/save Assumptions in st.session_state
```

### Behaviour

- **State**: one `Assumptions` object held in `st.session_state`; each form field
  writes back into it (immutable model ⇒ rebuild via `model_copy`).
- **Generate**: call `run_pipeline(assumptions)` (deterministic, no cache
  required — but may `@st.cache_data` keyed on `assumptions.fingerprint()` for
  snappiness). Show `result.summary` JSON.
- **Download**: `st.download_button` emitting each DataFrame as CSV (reuse
  `experience.io.storage` or `df.to_csv`); one button per claims frame +
  exposure + benchmarks.
- **Errors**: wrap `run_pipeline` in try/except and show `ExperienceError` via
  `st.error` — the UI is the only place errors are caught and displayed
  (HANDOVER error policy).
- **Charts**: render `result.ae` / `result.termination_ae` tables (Plotly is
  allowed here, or reuse matplotlib figures from `application.report`).

### Build

- Add optional deps in `pyproject.toml`:
  `[project.optional-dependencies] ui = ["streamlit>=1.30", "plotly>=5"]`.
- Run: `pip install -e ".[ui]"` then `streamlit run ui/app.py`.

### Test

- A thin smoke test that `ui` imports only the allowed API (or a ruff
  `lint.isort`/`flake8-import-restrictions` check on `ui/`), and that the core
  still has zero Streamlit imports after `ui/` is added.

---

## Acceptance for all three

`pytest` stays green (currently 52); `ruff check src tests` clean; `mypy src`
clean; baseline A/E = 1.0 and the 40-check scenario suite still passes with
lapse + presets + UI present. Only commit when asked.
