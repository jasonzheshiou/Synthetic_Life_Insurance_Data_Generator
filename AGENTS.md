# Life Insurance Data Generator (new)

## OVERVIEW
Rebuilt (pure-Python) life-insurance claims experience generator with A/E
analysis. Architecture: typed `Assumptions` (pydantic), two independent rate
layers — Layer A `BaseRates` drives ACTUALS, Layer B `ActuarialAssumptions`
drives EXPECTED (defaults derived from Layer A, so baseline A/E ~= 1 within
Poisson sampling noise, ~1/sqrt(target)) — date-bounded controls
(drift/volatility/shocks/ip_recovery) that touch actuals only, benefit-level
lapse model, single RNG stream (seed 42), explicit benefit registry, typed
error hierarchy, headless A/E reporting, and a thin Streamlit wrapper.

## SOURCE OF TRUTH
- Original project: `D:\PythonProjects\Bazaar\Working\GitHub_Projects\Life_Insurance_data_generator`
- Read `AGENTS.md` there before doing any work here — it documents the app structure, data flow, conventions, anti-patterns, A/E formulas, and run commands (Streamlit dashboard, data generation, pytest suite, wiki build).
- When porting code/config, copy the **numbers and actuarial tables** (rates, multipliers, weights, lapse tables, benchmark shape) from the original rather than re-deriving. Re-architect the **code**.

## REBUILD CONTRACT
- `HANDOVER.md`/`REMAINING-WORK.md` are the rebuild specs; `docs/review-and-results.md` documents the porting decisions and the 2026 refactor.
- Goals: new pure-Python architecture; core has **zero** Streamlit/Plotly imports; typed `Assumptions` config (no string-keyed controls); deterministic (seed=42); baseline A/E ≈ 1.0 within Poisson sampling noise; Streamlit UI is a later thin wrapper.
- Never copy the original's string-keyed trend controls, importlib auto-discovery, duplicate generators, or `return pd.DataFrame()` error handling.
- Layer contract (enforced by tests): Layer B changes affect EXPECTED only; Layer A + knobs affect ACTUALS only; controls never leak into the expected basis.

## CURRENT STATE
- Full implementation in place: `src/experience/` (application, analysis,
  assumptions, domain, io, rates, simulation, ui), CLI (`experience`),
  presets under `presets/`, 82-test suite, ruff/mypy/pytest CI, docs.
- Run gates with `make lint`, `make typecheck`, `make test`,
  `pytest -m verification`, and `python scripts/run_scenario_verification.py`
  (full-scale scenario checks, writes `artifacts/scenario_verification/`).
- Environment: Python >= 3.11 (CI runs 3.12); `pip install -e ".[dev]"`.
  Note mypy is configured for `python_version = "3.12"` (current numpy stubs
  require 3.12+ syntax).
