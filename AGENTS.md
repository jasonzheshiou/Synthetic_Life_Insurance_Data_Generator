# Life Insurance Data Generator (new)

## OVERVIEW
Brand-new, essentially empty repo. Currently only `readme.txt` exists; it points to the original project this is a rebuild/reference of.

## SOURCE OF TRUTH
- Original project: `D:\PythonProjects\Bazaar\Working\GitHub_Projects\Life_Insurance_data_generator`
- Read `AGENTS.md` there before doing any work here — it documents the app structure, data flow, conventions, anti-patterns, A/E formulas, and run commands (Streamlit dashboard, data generation, pytest suite, wiki build).
- When porting code/config, copy the **numbers and actuarial tables** (rates, multipliers, weights, lapse tables, benchmark shape) from the original rather than re-deriving. Re-architect the **code**.

## REBUILD CONTRACT
- `HANDOVER.md` is the authoritative spec for the rebuild. Read it first.
- Goals: new pure-Python architecture; core has **zero** Streamlit/Plotly imports; typed `Assumptions` config (no string-keyed controls); deterministic (seed=42); A/E ≈ 1.0 by construction; Streamlit UI is a later thin wrapper.
- Never copy the original's string-keyed trend controls, importlib auto-discovery, duplicate generators, or `return pd.DataFrame()` error handling.

## CURRENT STATE
- No source files, tests, manifests, or git repo yet in this directory.
- Do not assume any tooling (pytest, streamlit, mkdocs) is configured here until added.
