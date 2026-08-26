# Life Insurance Experience Data Generator — developer guide

## OVERVIEW
Pure-Python life-insurance claims experience generator with A/E analysis.
Architecture: typed `Assumptions` (pydantic); actuals are generated from a
base-rate model and the expected basis (the A/E denominator) is computed from a
separate actuarial-assumption model (defaults match, so baseline A/E ≈ 1 within
Poisson sampling noise ~1/sqrt(target)); date-bounded controls
(drift/volatility/shocks/ip_recovery) that touch actuals only; a benefit-level
lapse model (placeholder at present); single RNG stream (seed 42); explicit
benefit registry; typed error hierarchy; headless A/E reporting; and a thin
Streamlit wrapper.

## ARCHITECTURE CONTRACT
- Core has **zero** Streamlit/Plotly imports; the Streamlit UI is a thin
  presentation wrapper over the public `experience` API.
- Typed `Assumptions` config (no string-keyed controls); deterministic (seed 42).
- Layer contract (enforced by tests): actuarial-assumption changes affect
  EXPECTED only; base-rate + control changes affect ACTUALS only; controls never
  leak into the expected basis.
- Baseline A/E ≈ 1.0 within Poisson sampling noise.

## CURRENT STATE
- Full implementation in place: `src/experience/` (application, analysis,
  assumptions, domain, io, rates, simulation, ui), CLI (`experience`),
  presets under `presets/`, 83-test suite, ruff/mypy/pytest CI, docs.
- Run gates with `make lint`, `make typecheck`, `make test`,
  `pytest -m verification`, and `python scripts/run_scenario_verification.py`
  (full-scale scenario checks, writes `artifacts/scenario_verification/`).
- Environment: Python >= 3.11 (CI runs 3.12); `pip install -e ".[dev]"`.
  Note mypy is configured for `python_version = "3.12"` (current numpy stubs
  require 3.12+ syntax).
