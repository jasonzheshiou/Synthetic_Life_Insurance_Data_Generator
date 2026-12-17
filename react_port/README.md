# React port of the Streamlit dashboard

**Live app: <https://jasonzheshiou.github.io/life-insurance-experience.html>** — one
self-contained HTML file (**0.27 MB**) on GitHub Pages. No server, no install; every
ability of the Streamlit dashboard runs in the browser: presets, the typed
assumptions editor, synthetic data generation, A/E analysis, benchmark tables,
rate tables, the lapse model, headless reports and store I/O.

The page **ships no dataset**. It opens by running the ported pipeline itself —
a 20,000-policy, seed-42 sample in ~1 s — and the home badge proves the seed is
reproducible (a second full generation rebuilds the identical book, to 6 dp on A/E).
Trend/shock/drift magnitudes follow the presets exactly; the rows are the JS stream's
own, by design. The full **250,000-policy Python** run is published beside it as
`life-experience-store-250k.json.gz` (**10.11 MB gzipped**) and is transferred only
when *Data loading → Load the full 250,000-policy store* is clicked — that one is
number-for-number Python.

The Python engine in `../src/experience` stays the reference implementation. This
directory is a port of the **presentation + engine**, not a wrapper: the pipeline
(exposure → claims → expected basis → benchmarks → A/E → termination A/E → summary)
is re-implemented in `src/core/` and checked against stored Python output.

## Layout

| path | role |
| --- | --- |
| `src/core/` | engine: RNG, rates, simulation, analysis, reports, store I/O, YAML, zip |
| `src/ui/` | Streamlit-equivalent widgets, SVG charts, the 12 pages |
| `src/state.js` | the `st.session_state` equivalent (`useAppState`) |
| `src/app.js` | hash router (`#/page`) + the shared sidebar |
| `build.mjs` | esbuild bundle + inline CSS/data → `dist/life-experience.html` |
| `scripts/export_react_fixtures.py` | writes `sample/bundle.json` and `parity/` from Python |
| `test/parity.mjs` | analysis parity vs stored Python frames |
| `test/genparity.mjs` | generation parity (statistical) + in-browser analysis |
| `test/yaml.mjs` | YAML round-trip against `../presets/*.yaml` |
| `sample/store-250k.json.gz` | the full 250,000-policy store, fetched on demand |
| `test/fullstore.mjs` | fetch + inflate + rehydrate that store over real HTTP |
| `ref/` | screenshots of the Streamlit app used for visual comparison |
| `CONTRACT.md` | numeric tolerances and the fixed pipeline order |

## Build and test

```bash
cd react_port
npm install
PYTHONPATH=src ../.venv/bin/python scripts/export_react_fixtures.py  # fixtures
node test/parity.mjs     # 25/25 checks, worst delta 0.0e+0 on every Python frame
node test/genparity.mjs  # 251 checks, z ≤ 5 two-sample tests on generated data
node test/yaml.mjs       # all four presets parse byte-for-byte into the same object
node test/fullstore.mjs  # the on-demand 250k store: 0.27 MB page + 10.11 MB gz
npm run build            # → dist/life-experience.html (+ dist/index.html)
PORT=8512 npm run serve  # binds 0.0.0.0, so it is reachable over the tailnet
```

Deploying is two copies into the Pages repo (`jasonzheshiou.github.io`):
`dist/life-experience.html` → `life-insurance-experience.html` and
`dist/life-experience-store-250k.json.gz` → kept under its own name, because the
page fetches that relative path.

## Look and theme

The skin follows the Experience Investigation port (`work/streamlit_app`): warm-black
paper, amber accent, **Spectral** prose with **JetBrains Mono** labels and numbers,
chevron expanders, sticky table headers, and a control rail that collapses on desktop
and becomes an overlay drawer on a phone. Dark is the default; `?theme=light` (or
`localStorage.lie-theme=light`) switches the palette, as does a host page setting
`data-theme="light"` on `<html>`. Chart series colours are CSS variables, so a theme
switch restyles already-drawn SVGs without re-rendering.

## Evidence

* **The boot sample is self-generated and seed-reproducible.** Fresh browser →
  pipeline runs in ~1.7 s → badge: *"a second full generation reproduced it
  identically: 20,000 policies · 39,687 claims · A/E identical to 6 dp"*. The shipped
  file embeds 12 KiB of config (defaults, presets, constants) and zero rows.
* **Analysis is bit-exact.** A/E tables (891/892/890/890 rows), the four benchmark
  tables (106 × 13), IP termination A/E (718 × 7) and the run summary match the
  stored Python frames with worst relative delta **0.0e+0** — including the
  banker's-rounding ties (pandas `groupby().sum()` is Kahan-compensated and
  `Series.sum()` is numpy's pairwise reduce, both reproduced in `core/analysis.js`).
* **Generation is statistically identical.** 251 two-sample checks (Poisson z for
  counts, pooled z for category shares, Welch z for means) all pass at z ≤ 5;
  overall A/E on JS-generated data lands at 0.9904–0.9999 against the 1.0 target.
  250 000 policies generate in **4.6 s** (Python: ~15 s).
* **Lapse-null and `auto_calibrate` behaviours, `standard_mortality` (A/E 68.42) and
  `round(x, 4)` on 259 Python values** are asserted explicitly in `test/parity.mjs`.
* **Reports match file-for-file**: 24 artifacts with Python's names
  (`ae_<benefit>.csv`, `ae_<benefit>_by_year.{csv,png}`,
  `ae_<benefit>_age_gender.{csv,png}`, `ae_ip_termination{,_by_month}.{csv,png}`,
  `summary.json`); charts are redrawn on canvas in the same matplotlib style.
* **Visual parity** was checked screen-by-screen against `ref/*.png`
  (all 12 pages, same 1440-wide viewport).
* **The full book arrives on demand.** Over loopback the 10.11 MB store downloads,
  inflates and rehydrates in **649 ms**, adopting **250,000 policies** with A/E
  1.004 / 1.0143 / 1.0063 / 1.0023 (Death/CI/TPD/IP) and 5,020 Death claims.
* Under the re-skinned UI all **12 routes render with 0 console errors**, and the
  sidebar collapse, phone drawer and backdrop were driven and screenshotted.

## Known deviations

* **No bit-exact RNG parity.** JS cannot reproduce numpy's PCG64 streams, so
  generated rows differ; the distributions they follow are tested instead.
* The lapse age-bucket quirk in `rates/lapse.py` (array path always lands on the
  `66+` bucket) is **preserved deliberately**, so the two apps agree.
* Control segment dates are normalised to `YYYY-07-01` (σ rows to `YYYY-06-30`),
  matching how the Python loader keys its date-bounded controls.
* Gender is binarised in the A/E join key (the domain enum has two values).
* The store archive uses CSV inside the zip where Python writes parquet;
  `metadata.json` carries the same `assumptions` block plus `seed`/`fingerprint`.
* Unused config fields (`DiagnosisMixSpec.avg_age`/`.trend`, TPD/IP waiting-period
  and benefit weight lists) are stored and round-tripped but have no effect, as in
  Python.
