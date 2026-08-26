# User Guide — Life Insurance Experience Generator

Deterministic, pure-Python generator for life-insurance claims experience data
(Death / CI / TPD / IP) with actuarial A/E analysis. This guide covers running
the app from the CLI or the interactive **Streamlit dashboard**, configuring
assumptions, and setting up the date-bounded controls (drift, volatility,
shocks, IP recovery).

**Core guarantees**

- **Deterministic**: same seed ⇒ bit-identical output, every run.
- **A/E ≈ 1.0 at baseline**: overall A/E carries natural Poisson sampling
  noise (~1/√target, e.g. ±1.4% at 5,000 Death claims); controls produce
  observable deviations *inside their date windows only*.
- **Typed configuration**: one `Assumptions` model — no string-keyed controls.
- **Pure core**: zero Streamlit/Plotly imports in the library itself.

---

## 1. Installation

You need **Python 3.11 or newer** and a terminal (Command Prompt / PowerShell /
bash). Run this single command:

```bash
pip install -e ".[dev]"
```

What this does, in plain English:

- `pip install` installs Python packages.
- `-e` = **editable**: it installs this folder as a package but keeps pointing at
  the source code here, so edits take effect without reinstalling.
- `.[dev]` = "this project, plus the `dev` extras" — the test/lint/type tools and
  the Streamlit/Plotly packages the dashboard needs.

Minimal alternatives:

```bash
pip install -e .          # runtime only (no dashboard, no dev tools)
pip install -e ".[ui]"    # runtime + dashboard, no dev/test tools
```

**Where the `experience` command comes from.** `pip install` also creates a
command-line entry point named `experience` (a "console script" defined in
`pyproject.toml`). That is why you can type `experience ...` afterwards. If it is
not found in your terminal, use the equivalent
`python -m experience.application.cli ...` instead — the commands are identical.

Check it worked:

```bash
experience list-presets
```

## 2. Quick start (CLI)

Generate your first dataset:

```bash
experience generate --out data/run1
```

This builds a full synthetic dataset with the default settings (seed 42, 250,000
policies, study years 2015–2024) and saves it into a new folder `data/run1`.

Add `--report` to also write A/E charts, CSV tables and `summary.json`:

```bash
experience generate --out data/run2 --report
```

Use your own settings from a YAML/JSON assumptions file:

```bash
experience generate --assumptions examples/assumptions.yaml --out data/run3 --report
```

Inspect a saved run:

```bash
experience summary  --store data/run2           # claim counts + overall A/E per benefit
experience analyze  --store data/run2 --report  # recompute A/E, write charts
experience validate --store data/run2           # check the data files are well-formed
```

`generate` prints a JSON summary to stdout:

```json
{
  "n_policies": 250000,
  "fingerprint": "9c1a…",
  "benefits": {
    "Death": {"claims": 4987, "overall_ae": 0.997},
    "CI":    {"claims": 12054, "overall_ae": 1.005},
    "TPD":   {"claims": 7993, "overall_ae": 0.999},
    "IP":    {"claims": 15102, "overall_ae": 1.007, "overall_termination_ae": 1.011}
  }
}
```

`overall_ae` is the **incidence** A/E (new-claim counts vs base rates). Claim
counts are drawn from a Poisson distribution around the target, so the printed
counts and A/E values vary run to run (same seed ⇒ same values); IP has an
additional `overall_termination_ae` — observed monthly recovery/return-to-work
experience vs the assumed recovery-rate curves (see §8.3). Death, CI and TPD are
single-event benefits and carry no termination measure.

## 2a. Streamlit dashboard (interactive UI)

The same generator and analysis can be driven from a browser instead of the
CLI. The dashboard is a **thin wrapper** — it only presents what the core
computes, and shares the exact same deterministic pipeline, so numbers match
the CLI run-for-run.

### Launching

There are two equivalent ways to start the Streamlit dashboard:

1. **The project's shortcut** (recommended):

```bash
experience ui
```

2. **The standard Streamlit command** (same thing, written out):

```bash
streamlit run src/experience/ui/main.py
```

`experience ui` is just a shortcut that runs the `streamlit run ...` line for
you. Both open `http://localhost:8501` in your browser.

Extra options:

```bash
experience ui --headless   # start the server, but don't open a browser (server / WSL / SSH)
experience ui --port 8502  # use a different port
experience ui --dry-run    # just print the streamlit command it would run
```

The dashboard needs Streamlit + Plotly — included in the recommended
`pip install -e ".[dev]"` (or `pip install -e ".[ui]"`).

### The workflow (what to do, in order)

1. **Pick a starting point** — in the sidebar choose a **Preset** (or keep the
   defaults) and press **Apply preset**. `baseline` is the clean default.
2. **Tweak assumptions (optional)** — on the **Assumptions editor** page change
   the study window, claim targets, and the date-bounded controls, pressing
   **Apply** after each change.
3. **Generate** — press **Generate now** in the sidebar (or the *Data
   generation* page). This builds the deterministic dataset in-session.
4. **Analyse** — go to **A/E analysis** to read incidence A/E per benefit plus
   the IP termination A/E.
5. **Drill down** — *Claims analysis*, *Exposure analysis*, *Benchmark tables*,
   *Rate tables*.
6. **Export / revisit** — *Headless reports* writes PNG + CSV + JSON to disk;
   *Data loading* reloads a saved store later.

> The **Home** page repeats this workflow and links to every tab, and every page
> has a **“💡 How to use this page”** box at the top.

### The sidebar (present on every page)

| Control | What it does |
|---|---|
| **Preset** dropdown + **Apply preset** | Load a registered assumptions file (or keep the current one). |
| seed / study window / policies caption | Read-only summary of the active assumptions. |
| **Generate now** | Run the pipeline for the current assumptions and refresh the app. |
| **Clear dataset** | Drop the in-session result (and any loaded store). |

### The pages

| Page | Purpose |
|---|---|
| **Home** (Life Insurance Experience) | Getting-started guide: workflow, page map, key concepts, and a quick overview of the current dataset. |
| **Presets** | Browse and load ready-made assumption files. |
| **Assumptions editor** | Edit study window, claim targets, drift/volatility/shocks/IP-recovery controls; load/save assumptions as YAML. |
| **Data generation** | Run the deterministic pipeline (quick 20k or full); save the store to disk. |
| **Data loading** | Load a previously saved store (e.g. from `experience generate --out DIR`). |
| **A/E analysis** | *Main view* — incidence A/E by year/age + full grid, and IP termination (recovery) A/E. |
| **Claims analysis** | Per-benefit claim records and outcome distribution. |
| **Exposure analysis** | The policy book: demographics, issue/expiry terms, lapse outcomes. |
| **Benchmark tables** | The age/gender expected-basis grid stored with the dataset. |
| **Rate tables** | Layer A (base actuals) vs Layer B (actuarial assumptions) tables. |
| **Lapse model** | View/enable/disable the premium lapse model (placeholder at this stage). |
| **Headless reports** | Re-run and export per-benefit A/E PNG charts + `summary.json`. |

### Reading the results

- **A/E ≈ 1.0** means the generated experience matches your assumptions.
  Because Layer B (expected) defaults to Layer A (actuals), the baseline A/E is
  ~1.0 by construction; it only moves when you (a) diverge Layer B from Layer A,
  or (b) add controls that push the actuals away from the expected basis.
- **Controls** (drift / volatility / shocks / IP recovery) touch *actuals only*,
  so their effect shows up as A/E movement inside their date windows while the
  expected denominator stays fixed. An IP-recovery factor of `F` on a diagnosis
  shows up as termination A/E ≈ `F` for that diagnosis (see §6, §8.3).
- Generation is **deterministic** (fixed seed), so the same assumptions always
  reproduce the same dashboard numbers.

## 3. CLI reference

| Command | Flags | What it does |
|---|---|---|
| `generate` | `--assumptions FILE` (YAML/JSON), `--out DIR` (required), `--report` | Runs the pipeline, saves the store to `DIR`, prints summary JSON. With `--report`, A/E charts + `summary.json` are written to `DIR/artifacts/`. |
| `analyze` | `--store DIR` (required), `--report` | Reloads a saved store, recomputes A/E using the assumptions embedded in its `metadata.json`, prints overall A/E per benefit. With `--report`, writes charts to `DIR/artifacts/`. |
| `validate` | `--store DIR` (required) | Checks every DataFrame against its column contract; exits non-zero on violation. |
| `summary` | `--store DIR` (required) | Prints claim counts and overall A/E per benefit. |
| `sync-actuarial` | `--assumptions FILE` (required) | **Manual trigger**: sets the actuarial assumption layer (Layer B, drives Expected) equal to the base actual rates layer (Layer A, drives Actuals) in the given assumptions file. Re-anchors A/E back to ~1.0. |

## 3a. Rate layers — base actuals vs actuarial assumptions

The numeric rate tables live in two **independent, modular layers**
(`src/experience/rates/`), and the date-bounded controls (drift/volatility/
shocks/ip_recovery) are a third thing that only ever touches Actuals:

```
Layer A — BaseRates            (rates/base_rates.py)
  Drives the simulated ACTUALS only: incidence claim counts, claim attributes
  (diagnosis mix, specific diagnoses) and simulated terminations (base
  recovery curves, before the ip_recovery knob).
  NEVER used to compute Expected.

Knobs — drift / volatility / shocks / ip_recovery   (assumptions/controls.py)
  Date-bounded multipliers applied to ACTUAL generation only.
  Never touch either rate layer.

Layer B — ActuarialAssumptions (rates/actuarial.py)
  The assumption behind how EXPECTED is calculated: expected incidence model
  (age rates, gender factors, occupation multipliers, calibrate_to_target)
  and assumed termination/recovery curves.
  Applied STRICTLY to Expected, never to generation.

A/E = Actual (Layer A × knobs) ÷ Expected (Layer B only)
```

- Both layers **default to the same rate tables**, so baseline A/E ≈ 1.0 by
  construction.
- Tweak them **independently**:
  - Edit the `base_rates:` / `actuarial_assumptions:` sections of your
    assumptions YAML/JSON (or standalone files via
    `experience.rates.load_base_rates` / `load_actuarial_assumptions`).
  - Or in Python: `Assumptions(base_rates=..., actuarial_assumptions=...)`.
- **Trigger to re-anchor**: `experience sync-actuarial --assumptions FILE`
  (or `experience.rates.sync_actuarial_to_base(assumptions)`) sets Layer B :=
  Layer A after you change base rates, before you apply your own assumption
  tweaks on top of Layer B.
- Typical investigation workflow: keep Layer A at base actuals, tweak Layer B
  (your own actuarial view), run `generate`, and read the A/E deviations —
  that is exactly what A/E is for.

## 4. Python API

```python
from experience import Assumptions, run_pipeline, compute_ae
from experience.io import save_store, load_store

result = run_pipeline(Assumptions(n_policies=250_000))   # seed=42 by default
print(result.summary)          # claim counts + overall A/E per benefit
store = result.store           # validated DataStore (exposure, claims, benchmarks)
ae_death = result.ae["Death"]  # DataFrame: Age/Gender/Year/Actual/Expected/AE

save_store(store, "data/run1")            # parquet (+ metadata.json), CSV fallback
loaded = load_store("data/run1")          # round-trips exactly
```

`run_pipeline(assumptions=None, *, report_dir=None)` is the single application
entrypoint; `compute_ae(store, assumptions)` is the single analysis entrypoint.

## 5. Assumptions configuration

All settings live in one frozen Pydantic model (`experience.assumptions.model.Assumptions`):

| Field | Type / default | Meaning |
|---|---|---|
| `seed` | int, **42** | RNG seed. Same seed ⇒ identical output. |
| `study_start` | date, 2015-01-01 | First day of the study period. |
| `study_end` | date, 2024-12-31 | Last day (must be after `study_start`). |
| `n_policies` | int, 250_000 | Size of the simulated policy population. |
| `targets` | dict benefit→int | Claim-count targets: Death 5000, CI 12000, TPD 8000, IP 15000. Must cover all four benefits and be > 0. |
| `expected_basis` | `"investigation"` \| `"auto_calibrate"` | Basis for Expected in A/E (see §7). |
| `drift`, `volatility`, `shocks`, `ip_recovery` | lists of segments, default empty | The date-bounded controls (see §6). |

### 5.1 Assumptions files (YAML / JSON)

Files are parsed by extension (`.json` → JSON, anything else → YAML). Enums are
plain strings; dates are ISO `YYYY-MM-DD`:

```yaml
seed: 42
study_start: "2015-01-01"
study_end: "2024-12-31"
n_policies: 250000
targets:
  Death: 5000
  CI: 12000
  TPD: 8000
  IP: 15000
expected_basis: investigation

# --- the two modular rate layers (see §3a) --------------------------------
base_rates:            # Layer A: drives simulated ACTUALS
  # incidence_age_tables / gender_factors / occupation_classes /
  # diagnosis_mix / specific_diagnoses / base_recovery_curves
  ...
actuarial_assumptions:  # Layer B: drives how EXPECTED is calculated
  # expected_incidence_age_tables / gender_factors / occupation_multipliers /
  # assumed_recovery_curves / calibrate_to_target
  ...

drift: []
volatility: []
shocks: []
ip_recovery: []
```

The `base_rates:` and `actuarial_assumptions:` sections are large (they hold
every rate table). A fresh `Assumptions()` written out contains both in full;
`experience sync-actuarial --assumptions FILE` keeps Layer B anchored to Layer A.

In Python, use `experience.assumptions.io.load_assumptions(path)` /
`save_assumptions(assumptions, path)`. Invalid files raise a typed
`ConfigurationError` with the offending field — nothing is silently defaulted.

## 6. Controls — date ranges and semantics

All four control types are **lists of dated segments**. A segment only acts on
dates inside its window; every neutral value (slope `0`, factor `1.0`, sigma
`0`) is an exact no-op, so adding a neutral segment never changes the output.

**General rules**

- Windows are **inclusive**: `start_date <= d <= end_date`.
- A date outside all segments of a control type contributes baseline
  (factor 1.0 / sigma 0.0) — controls cannot leak outside their windows.
- **Overlapping segments: the latest-defined segment wins** (list order).
- `benefit` may be omitted (`null`) to apply a drift/volatility segment to all
  four benefits; shocks and recovery are inherently per-benefit/per-diagnosis.

**How the rate multiplier is composed** for a benefit at date `d`:

```
multiplier(d) = [1 + (drift_factor(d) − 1) + Σ (shock_factor − 1)] × noise(d, year)
```

i.e. each control's *excess over baseline* composes additively (no double
counting), and volatility noise multiplies the result. The Expected basis for A/E
always uses base rates **without** controls — that is what makes control effects
visible in A/E while keeping the baseline at 1.0.

### 6.1 Drift (`drift`) — linear trend over a window

| Field | Constraint | Meaning |
|---|---|---|
| `benefit` | benefit name or null (all) | Which line(s) drift. |
| `start_date`, `end_date` | dates, end ≥ start | Window; slope is measured **from `start_date`**. |
| `slope_per_year` | −0.9 … 5.0 | Annual rate change: factor(d) = 1 + slope × years_since(start_date). |

```yaml
drift:
  - benefit: Death            # null would apply to all benefits
    start_date: "2018-01-01"
    end_date: "2024-12-31"
    slope_per_year: 0.10      # +10%/yr from Jan 2018 -> ~x1.65 by mid-2024
```

Effect in A/E: the trend appears **inside** the window (rising/falling year over
year). Because claim targets are fixed, extra mass is drawn out of the rest of
the period — expect A/E < 1 outside the window when drifting up.

### 6.2 Volatility (`volatility`) — per-year noise

| Field | Constraint | Meaning |
|---|---|---|
| `benefit` | benefit name or null (all) | Which line(s) get noise. |
| `start_date`, `end_date` | dates | Window of years affected. |
| `sigma` | 0 … 1 | σ of a per-year multiplier drawn from N(1, σ), once per (benefit, year). |

```yaml
volatility:
  - benefit: IP
    start_date: "2015-01-01"
    end_date: "2024-12-31"
    sigma: 0.3                # ±~30% year-to-year swing in the rate multiplier
```

Effect: **mean unchanged, dispersion up** — total claims stay at target and
overall A/E stays ≈ 1, but year-over-year claim counts vary more. `sigma: 0`
consumes no RNG draws (exact no-op).

### 6.3 Shocks (`shocks`) — sudden jumps over a window

| Field | Constraint | Meaning |
|---|---|---|
| `name` | non-empty string | Label for the event (e.g. `covid`). |
| `start_date`, `end_date` | dates | Window of the jump. |
| `factors` | dict benefit → float > 0 | Multiplicative factor per affected benefit; benefits not named are untouched. |

```yaml
shocks:
  - name: covid
    start_date: "2020-01-01"
    end_date: "2022-12-31"
    factors:
      Death: 1.5              # +50% mortality in 2020-2022 only
```

Effect: a visible spike **exactly** inside the window, none outside (with fixed
targets, A/E dips slightly outside to conserve total claims). Multiple shocks on
the same benefit compose additively via their excesses.

### 6.4 IP recovery (`ip_recovery`) — termination / return-to-work scaling

| Field | Constraint | Meaning |
|---|---|---|
| `start_date`, `end_date` | dates | Window; applies to claims whose **onset date** falls inside it. |
| `factors` | dict diagnosis → float > 0 | Multiplier on the monthly recovery-rate curve per diagnosis category. |

Diagnosis categories (IP): `Mental Health`, `Musculoskeletal`, `Cancer`,
`Cardiovascular`, `Injury/Accident`, `Other`.

```yaml
ip_recovery:
  - start_date: "2022-01-01"   # e.g. faster mental-health recovery after 2022
    end_date: "2024-12-31"
    factors:
      Mental Health: 2.0       # double the monthly return-to-work rate
```

Effect: **shorter claim durations and a higher `is_recovered` share** for the
named diagnosis inside the window. The effect is directly observable in the
**termination A/E**: observed monthly recovery rates vs the assumed curves come
out at ≈ the applied factor (e.g. ×2.0 → termination A/E ≈ 2.0) for that
diagnosis, while all other diagnoses stay at ≈ 1. Incidence A/E and claim counts
are deliberately unaffected — this control acts on termination simulation only.

### 6.5 Worked example — multiple controls with overlapping windows

```yaml
seed: 42
study_start: "2015-01-01"
study_end: "2024-12-31"
n_policies: 250000
targets: {Death: 5000, CI: 12000, TPD: 8000, IP: 15000}
expected_basis: investigation

drift:
  - benefit: null              # all benefits trend up slowly from 2019
    start_date: "2019-01-01"
    end_date: "2024-12-31"
    slope_per_year: 0.02
  - benefit: CI                # ...and CI gets a steeper override from 2021
    start_date: "2021-01-01"   # (latest-defined segment wins inside this window)
    end_date: "2024-12-31"
    slope_per_year: 0.06

shocks:
  - name: covid
    start_date: "2020-01-01"
    end_date: "2022-12-31"
    factors: {Death: 1.5, CI: 1.2}

volatility:
  - benefit: null
    start_date: "2015-01-01"
    end_date: "2024-12-31"
    sigma: 0.1

ip_recovery:
  - start_date: "2022-01-01"
    end_date: "2024-12-31"
    factors: {Mental Health: 1.5}
```

Run it with `experience generate --assumptions examples/assumptions.yaml --out data/run --report`
and inspect the per-year A/E charts in `data/run/artifacts/`.

## 7. Expected basis (`expected_basis`)

- **`investigation`** (default): Expected is computed from the **actuarial
  assumption layer** (Layer B) applied to exposure — your assumption tables.
  A/E then measures generated claims against *your* assumptions, so any
  deviation between Layer B and the actual-generation basis shows up as A/E
  movement. This is the basis for real analysis.
  - Layer B has a `calibrate_to_target` flag (default `true`): expected counts
    are scaled so their total equals the claim target, keeping baseline A/E ≈ 1.
    Set it to `false` for a pure rate × exposure expectation (no scaling).
- **`auto_calibrate`** (opt-in): per-cell expectations are re-anchored to the
  accepted claims of this run. A/E ≈ 1 by definition — useful only as a
  sanity/regression check that the pipeline is self-consistent, never for
  measuring assumption deviation.

## 8. Outputs

### Saved store layout (`generate --out DIR`)

```
DIR/
├── exposure.csv              # one row per policy (demographics, sums insured, issue/expiry)
├── exposure.parquet          # same data, written when pyarrow is available
├── death_claims.csv/.parquet # claim rows incl. outcome, decline reason
├── ci_claims.csv/.parquet    # + diagnosis category/specific diagnosis
├── tpd_claims.csv/.parquet   # + waiting/benefit period, definition (no termination fields)
├── ip_claims.csv/.parquet    # + is_recovered, recovery_date, claim_duration_months, months_paid
├── benchmarks/               # per-benefit benchmark rate tables (Death/CI/TPD/IP)
└── metadata.json             # seed, fingerprint, full assumptions block
```

Every stored frame is written as CSV; parquet is written alongside when pyarrow
is available. `metadata.json` embeds the complete assumptions, so `analyze` can
reproduce the exact A/E basis later.

### A/E tables (`result.ae[benefit]`)

Columns: `Age`, `Gender`, `Year`, `Actual`, `Expected`, `AE`. `AE` is NaN where
Expected = 0 and Actual > 0 (uninsurable cell). Overall A/E = ΣActual / ΣExpected.

### Termination (recovery) A/E (`result.termination_ae[benefit]`)

For **IP only**, a second A/E measures the *continuation* experience: observed
monthly recovery/return-to-work rates of open claims against the assumed
recovery-rate curves in the actuarial assumption layer — the same "assumed basis
excludes user controls" design as incidence A/E. Death, CI and TPD have no
termination model (they are single-event benefits). Columns per (diagnosis
category × duration month, 0-based):

| Column | Meaning |
|---|---|
| `Diagnosis`, `DurationMonth` | cell key |
| `Exposed` | claims open during that duration month (restricted to months actually observable before study end) |
| `Recovered` | claims terminating by recovery in that month |
| `ObservedRate` / `AssumedRate` | Recovered/Exposed vs the assumed curve value for the month |
| `AE` | ObservedRate / AssumedRate (NaN where assumed rate is 0) |

Overall termination A/E = ΣRecovered / Σ(Exposed × AssumedRate). At baseline it
is ≈ 1 by construction; an `ip_recovery` factor of F on a diagnosis shows up as
termination A/E ≈ F for that diagnosis. Access in Python via
`experience.analysis.termination.compute_termination_ae(store, assumptions)` and
`overall_termination_ae(table)`.

### Report artifacts (`--report`)

Per benefit: `ae_<benefit>_by_year.png` (incidence A/E over time),
`ae_<benefit>_age_gender.png` (5-year age bands × gender), and for IP
`ae_ip_termination_by_month.png` (termination A/E by duration month) —
plus a `summary.json` with overall incidence **and** termination A/E plus claim
counts. Matching CSV tables are also written: `ae_<benefit>.csv`,
`ae_<benefit>_by_year.csv`, `ae_<benefit>_age_gender.csv`, and for IP
`ae_ip_termination.csv` / `ae_ip_termination_by_month.csv`. Charts are written
by the headless reporting module only — never by the core library.

## 9. Testing & verification

```bash
make lint          # ruff check + format check over src/ tests/
make typecheck     # mypy over the package
make test          # full pytest suite (83 tests)
pytest -m verification   # pre-UI verification gate only
python scripts/run_scenario_verification.py   # full-scale scenario report (40 checks, artifacts/)
```

The verification gate asserts: baseline A/E ≈ 1.0 for all benefits; each control
has an observable effect in the right direction and window; neutral controls are
bit-exact no-ops; and A/E charts are emitted as test artifacts. See
[scenario-verification-report.md](scenario-verification-report.md) for a worked
full-scale run with graphs of every scenario.

## 10. Determinism notes

- One RNG stream per run, created from `seed` at the pipeline entrypoint; draw
  order is fixed (exposure → Death → CI → TPD → IP claims). No module-import-time
  seeding, no global state.
- A control that names only some benefits leaves the other benefit lines
  **bit-identical** to a run without it — verified in the scenario suite.
- `Assumptions.fingerprint()` (16-hex) is stored in every DataStore's metadata so
  two runs can be compared for configuration identity.
