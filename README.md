# 🇦🇺 Life Insurance Experience Data Generator

> **Deterministic, pure-Python generator of synthetic Australian life-insurance claims experience data — Death, Critical Illness (CI), Total & Permanent Disability (TPD), and Income Protection (IP) — with built-in Actual/Expected (A/E) analysis.**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python)](https://www.python.org)
[![Streamlit](https://img.shields.io/badge/Built%20with-Streamlit-FF4B4B?style=for-the-badge&logo=streamlit)](https://streamlit.io)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg?style=for-the-badge)](LICENSE)
[![Status: In Development](https://img.shields.io/badge/Status-In%20Development-orange?style=for-the-badge)](#)

**Open the app (React port): <https://jasonzheshiou.github.io/life-insurance-experience.html>**
— hosted by GitHub Pages as a single self-contained file (no server, no install). It is this
project's Streamlit dashboard rebuilt in React: presets, assumptions editor, synthetic data
generation, A/E analysis, benchmark and rate tables, the lapse model, headless reports and store
I/O all run in the browser. The file is **0.27 MB**: it ships no dataset and opens by
**generating its own 20,000-policy sample from seed 42** — same seed, identical book, with
every preset's shocks, drifts and trends applied by the ported engine. The exact
**250,000-policy Python** run (10.1 MB compressed) stays available on demand from the
*Data loading* page. Port source and parity evidence: [react_port](./react_port/README.md).

**Docs:** [AGENTS](./AGENTS.md) | [User guide](./docs/usage.md) | [Assumptions reference](./docs/assumptions-reference.md) | [Scenario verification](./docs/scenario-verification-report.md) | [Review & results](./docs/review-and-results.md) | [License](./LICENSE)

## What this project does

This project generates **controllable synthetic life-insurance
experience data** — policy exposure, claim records, and the benchmark basis for
four benefits — and pairs every run with **Actual/Expected (A/E) analysis**.

It is a **playground for data-analysis, machine-learning, and AI workflows**:
instead of hunting for real (and privacy-restricted) insurance datasets, you get
clean synthetic data with a known ground truth, plus the ability to **deliberately
inject patterns** — trends, shocks, noise, faster or slower claim recovery — and
then test whether an analysis or model can detect them.

Key properties:

- **Deterministic** — a fixed seed (default `42`) reproduces the exact same data,
  every run, on any machine.
- **Controllable** — a single typed `Assumptions` configuration drives the whole
  design: study window, population size, claim targets, and date-bounded controls
  (drift, volatility, shocks, IP recovery).
- **A/E built in** — actual claims are generated from a base-rate model and the
  expected basis is computed from a separate actuarial-assumption model. They
  match by default, so baseline A/E ≈ 1.0; diverging them (or adding controls)
  produces measurable deviations you can use as analysis targets.
- **Safe synthetic data** — no real policyholders, no confidential records.
- **Headless or interactive** — drive it from the CLI, the Python API, or a thin
  Streamlit dashboard.

## 🤖 Built with agentic coding

This entire project was created through **agentic coding** — built mainly with
local models (**Qwen3.6 38B A2B** and **Qwen3 3.8 27B**) using **OpenCode** and a
**DeepSeek harness** — as a working illustration that a complete actuarial data
generator and analysis tool can be produced this way.

### What This Proves
| Capability | Status |
|-----------|--------|
| Pure-Python, deterministic claims-experience generator | ✅ Built |
| Controllable synthetic data (drift / shock / volatility / recovery) | ✅ Implemented |
| Actual/Expected analysis (incidence + IP termination) | ✅ Working |
| Streamlit dashboard (thin wrapper) | ✅ Working |
| Test suite + verification gates | ✅ Working |
| Agentic, AI-assisted development with local models | ✅ In progress |

---

## ⚠️ In Development — Expect Bugs & Inconsistencies

**This project is actively under development.** You may encounter:

- Bugs, inconsistent methodologies, or incomplete features
- Breaking changes between versions
- Statistical methods that are still being refined

**This is intentional** — the project is a playground for testing AI-assisted
data-analysis techniques, so errors and unreasonable outputs will be addressed
gradually as the generated data is used more heavily for other testing purposes.
**Feedback and comments are welcome.**

> **Note:** the **lapse model is currently a placeholder**. It is wired through
> the pipeline and the Streamlit UI, but it does not yet drive a full lapse
> experience model.

---

## 📋 Quick Navigation

<details>
<summary><strong>🚀 Quick Start</strong> — Install, generate, open the UI</summary>

You need **Python 3.11 or newer** and a **terminal** (Command Prompt, PowerShell,
or a Mac/Linux terminal). Work through these steps in order.

**Step 1 — Install the project (one command).**

```bash
pip install -e ".[dev]"
```

In plain English: this installs this folder into your Python environment, plus
all the extra packages the dashboard and dev tools need.

- `pip install` = install Python packages.
- `-e` = **editable**: it keeps pointing at this folder's code, so edits take
  effect without reinstalling.
- `.[dev]` = "this project, plus the `dev` extras" (includes Streamlit/Plotly so
  the dashboard works too).

**Step 2 — Check it worked.**

```bash
experience list-presets
```

`experience` is a small command that the install step created for you (a
"console script" defined in `pyproject.toml`). It should print the preset names.
If your terminal says `experience` is not found, use the equivalent longer form
`python -m experience.application.cli ...` instead (the commands are identical).

**Step 3 — Generate your first dataset.**

```bash
experience generate --out data/run1
```

This builds a full synthetic dataset with the default settings (seed 42, 250,000
policies, study years 2015–2024) and saves it into a new folder `data/run1`.

Add `--report` to also write A/E charts, CSV tables and `summary.json`:

```bash
experience generate --out data/run2 --report
```

**Step 4 — Open the dashboard (Streamlit).**

There are two equivalent ways to start it — pick either one:

```bash
experience ui
# ...is a shortcut that runs this standard Streamlit command for you:
streamlit run src/experience/ui/main.py
```

Both open `http://localhost:8501` in your browser. If you are used to Streamlit,
the second line is the familiar `streamlit run <script>` form.

Extra UI options:

```bash
experience ui --headless   # start the server, but don't open a browser
experience ui --port 8502  # use a different port
```

**Step 5 — Design your data from the UI** (the same controls also work via a YAML
file, shown in the "Controllable Synthetic Data" section below):

1. **Pick a starting point** — in the sidebar choose a **Preset** (e.g.
   `baseline`) and press **Apply preset**.
2. **Tweak the assumptions (optional)** — on the **Assumptions editor** page set
   the study window, population size, claim targets, and the date-bounded
   controls (drift / volatility / shocks / IP recovery), pressing **Apply** after
   each change.
3. **Generate** — press **Generate now** in the sidebar (or on the *Data
   generation* page) to build the dataset in-session.
4. **Analyse** — open **A/E analysis** to read incidence A/E per benefit and the
   IP termination A/E.
5. **Export / revisit** — *Headless reports* writes PNG + CSV + JSON to disk;
   *Data loading* reloads a saved store later.

Every page has a **“💡 How to use this page”** box, and the **Home** page repeats
this workflow with a page map. The CLI and UI share the same deterministic
pipeline, so numbers match run-for-run.

</details>

<details>
<summary><strong>🎛️ Controllable Synthetic Data</strong> — how to design a run</summary>

The whole design lives in one `Assumptions` object (YAML/JSON on disk, pydantic in
Python). The essential fields:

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
```

On top of the baseline you can inject **date-bounded patterns** (they affect
generated actuals only, so they show up in A/E):

| Control | What it does | Example effect |
|---------|--------------|----------------|
| `drift` | linear trend in a benefit's rate over a window | rising Death A/E inside the window |
| `shocks` | sudden multiplicative jump over a window | a COVID-style mortality spike |
| `volatility` | per-year noise on a benefit | more year-to-year scatter, same mean |
| `ip_recovery` | multiplier on IP monthly recovery rates | faster/slower return-to-work, visible in termination A/E |

```yaml
drift:
  - benefit: Death
    start_date: "2018-01-01"
    end_date: "2024-12-31"
    slope_per_year: 0.10          # +10%/yr

shocks:
  - name: covid
    start_date: "2020-01-01"
    end_date: "2022-12-31"
    factors: {Death: 1.5}         # +50% mortality in 2020–2022

volatility:
  - benefit: IP
    start_date: "2015-01-01"
    end_date: "2024-12-31"
    sigma: 0.3                    # ±~30% year-to-year swing

ip_recovery:
  - start_date: "2022-01-01"
    end_date: "2024-12-31"
    factors: {Mental Health: 2.0} # double mental-health recovery
```

Run it with:

```bash
experience generate --assumptions my_design.yaml --out data/run --report
```

The full field reference (every control field, constraint, and semantics) is in
the [User guide → Controls](docs/usage.md), and the underlying rate tables are
documented in the [Assumptions reference](docs/assumptions-reference.md).

</details>

<details>
<summary><strong>📁 Saved Outputs</strong> — CSV files, parquet, and reports</summary>

Every saved store writes **CSV files** for all tables; parquet is written
alongside when pyarrow is available:

```text
DIR/
├── exposure.csv / exposure.parquet
├── death_claims.csv / death_claims.parquet
├── ci_claims.csv / ci_claims.parquet
├── tpd_claims.csv / tpd_claims.parquet
├── ip_claims.csv / ip_claims.parquet
├── benchmarks/
│   ├── Death.csv / Death.parquet
│   ├── CI.csv / CI.parquet
│   ├── TPD.csv / TPD.parquet
│   └── IP.csv / IP.parquet
└── metadata.json                  # seed, fingerprint, full assumptions block
```

`--report` (or the *Headless reports* UI page) also writes, per benefit:

- `ae_<benefit>_by_year.png` / `.csv` — A/E over time
- `ae_<benefit>_age_gender.png` / `.csv` — A/E by 5-year age band × gender
- `ae_ip_termination_by_month.png` / `.csv` — IP recovery A/E by duration month
- `summary.json` — overall incidence + termination A/E and claim counts

See the [User guide → Outputs](docs/usage.md) for the full output contract.

</details>

<details>
<summary><strong>📐 What A/E Measures</strong></summary>

- **Incidence A/E** compares actual claims to expected claims by age, gender and
  year. Overall A/E = ΣActual / ΣExpected; ≈ 1.0 means the generated experience
  matches the assumed basis.
- **IP termination A/E** compares observed monthly recovery rates to the assumed
  recovery curves, by duration month (IP only — Death/CI/TPD are single-event
  benefits with no recovery model).
- Baseline A/E ≈ 1.0 by construction; controls create deviations in the right
  direction and window — see the
  [Scenario verification report](docs/scenario-verification-report.md).

</details>

<details>
<summary><strong>📁 Project Structure</strong></summary>

```text
src/experience/
  application/   CLI, orchestrator (run_pipeline), headless report writer
  analysis/      A/E (incidence + termination), expected basis
  assumptions/   typed Assumptions model, segment controls, YAML/JSON io
  domain/        enums, constants, DataStore, errors
  io/            store persistence (CSV + optional parquet + metadata)
  presets.py     registered preset loader
  rates/         base rates, actuarial assumptions, lapse model
  simulation/    exposure, claims, benchmarks (vectorised, single RNG stream)
  ui/            Streamlit dashboard (pages, widgets, session store)
tests/           pytest suite incl. preset contracts and UI gates
presets/         ready-made assumption YAML files
```

</details>

<details>
<summary><strong>⚠️ Limitations & Assumptions</strong></summary>

- Synthetic data for analysis and testing, not for pricing, reserving, or
  regulatory use.
- Rates are based on public Australian-style experience, not a specific company
  dataset.
- Claims are generated independently (no clustering).
- The population is stationary (no migration or demographic shifts).
- CI/TPD definitions are simplified and exclusions are limited.
- The lapse model is a placeholder at this stage.

</details>

<details>
<summary><strong>📚 Documentation</strong></summary>

- [User guide](docs/usage.md) — install, CLI, Streamlit, Python API, controls, outputs
- [Assumptions reference](docs/assumptions-reference.md) — base rates, gender,
  occupation, diagnosis mix, recovery curves
- [Scenario verification report](docs/scenario-verification-report.md) —
  full-scale A/E checks and control effects
- [Review & results](docs/review-and-results.md) — review findings, measured
  results, and code-quality notes

</details>

<details>
<summary><strong>🧪 Testing</strong></summary>

```bash
make lint               # ruff check + format check
make typecheck          # mypy
make test               # full pytest suite
pytest -m verification  # pre-UI verification gate
python scripts/run_scenario_verification.py
```

The suite covers store round-trips (CSV/parquet presence), preset contracts, UI
gates, and the layer/control contracts; the scenario script produces the
full-scale report linked above.

</details>

<details>
<summary><strong>📄 License</strong></summary>

This project is released under the **MIT License**. You are free to use, modify,
and distribute it, subject to the conditions in the [LICENSE](./LICENSE) file.

The generated datasets and A/E outputs are **synthetic** and provided for
research, learning, and testing only — see the Limitations & Assumptions section
above.

</details>

---

*Last updated: 2026 | Project status: under development — feedback and comments welcome*
