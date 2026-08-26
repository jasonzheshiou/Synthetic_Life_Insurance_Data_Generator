# Life Insurance Experience Data Generator

Deterministic, pure-Python generator of life insurance claims experience data
with built-in Actual/Expected (A/E) analysis. Rebuilt from the original
`Life_Insurance_data_generator` project with a clean two-layer rate design:

- **Layer A (`BaseRates`)** drives the simulated ACTUALS (claims, lapses,
  attributes).
- **Layer B (`ActuarialAssumptions`)** drives how EXPECTED is calculated.
  Defaults equal Layer A, so baseline A/E ≈ 1.0 (within Poisson sampling
  noise ~1/√target); presets or control segments (drift / volatility /
  shocks / IP recovery) create observable deviations inside their date
  windows.

Configuration is a single typed `Assumptions` (pydantic) model — no
string-keyed controls. The pipeline is deterministic: the same seed
(default 42) always produces identical output.

## Install

```bash
pip install -e ".[dev]"    # core + pytest, ruff, mypy, matplotlib, streamlit, plotly
# optional extras:
pip install -e ".[ui]"     # Streamlit dashboard only
pip install -e ".[report]" # headless matplotlib A/E charts only
```

Requires Python >= 3.11.

## Usage

Console script `experience`:

| Command | Purpose |
| --- | --- |
| `experience generate --preset baseline` | run the pipeline, save the store (+ A/E report) |
| `experience generate --assumptions my.yaml` | same, from a YAML/JSON assumptions file (mutually exclusive with `--preset`) |
| `experience analyze --store <dir>` | recompute A/E from a saved store |
| `experience validate --store <dir>` | check a saved store against its column contracts |
| `experience summary --store <dir>` | claim counts + overall A/E per benefit |
| `experience sync --assumptions my.yaml` | set the actuarial layer equal to the base rates |
| `experience list-presets` | print registered preset names |
| `experience ui` | launch the Streamlit UI (`--port`, `--headless`, `--dry-run`) |

Registered presets: `baseline`, `covid`, `mental_health_stress`, `custom`,
`standard_mortality` (a Layer-B fragment whose assumed mortality table
deliberately differs from the generation basis, so A/E deviates from 1.0).

## Streamlit UI

```bash
experience ui
# or
streamlit run src/experience/ui/main.py
```

The UI is a thin presentation wrapper: it imports only the public
`experience` API and contains no actuarial logic. The core package never
imports `streamlit`/`plotly` (enforced by `tests/test_ui.py`).

## Tests

```bash
pytest                  # full suite
pytest -m verification  # pre-UI verification gate (baseline A/E, control sensitivity, charts)
make lint               # ruff check + format check
make typecheck          # mypy
make test               # pytest
make verify             # pytest -m verification
```

CI (`.github/workflows/ci.yml`, Python 3.12) runs `pip install -e ".[dev]"`,
`ruff check src tests`, `ruff format --check src tests`, `mypy`, and
`pytest`.

## Layout

```
src/experience/
  application/   CLI, orchestrator (run_pipeline), headless report writer
  analysis/      A/E (incidence + termination), expected basis
  assumptions/   typed Assumptions model, segment controls, YAML/JSON io
  domain/        enums, constants, DataStore, errors
  io/            store persistence (parquet/CSV + metadata)
  presets.py     registered preset loader
  rates/         Layer A / Layer B tables, lapse model, layer sync
  simulation/    exposure, claims, benchmarks (vectorised, single RNG stream)
  ui/            Streamlit dashboard (pages, widgets, session store)
tests/           pytest suite incl. preset contracts and UI gates
presets/         ready-made assumption YAML files
```
