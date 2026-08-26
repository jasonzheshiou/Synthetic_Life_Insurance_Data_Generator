"""Life Insurance Experience - Streamlit dashboard (home / getting-started page).

Thin wrapper over the ``experience`` application: this page only orients the
user and presents ``PipelineResult`` / ``DataStore`` data; no actuarial logic
lives here.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the src/ layout importable when the package is not pip-installed.
_SRC = Path(__file__).resolve().parents[2]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import streamlit as st

from experience import BenefitType
from experience.ui.store import active_views, ae_by_year_figure, summary_frame
from experience.ui.widgets.controls import benefit_selector, render_sidebar

render_sidebar()
st.title("Life Insurance Experience")
st.caption("Deterministic claims-experience studio. Pick a preset, generate, explore.")

st.markdown("## Getting started")
st.markdown(
    """
This app generates a **deterministic** life-insurance claims book and measures the
**Actual vs Expected (A/E)** experience. The recommended flow is:

1. **Presets** — choose a starting set of assumptions (or keep the defaults in the sidebar).
2. **Assumptions editor** — *(optional)* tweak the study window, claim targets and the
   date-bounded controls (drift / volatility / shocks / IP recovery).
3. **Data generation** — build the dataset. The sidebar **Generate now** button does the same thing.
4. **A/E analysis** — read the results: incidence A/E per benefit, plus the IP
   termination (recovery) A/E.
5. **Explore** — drill into *Claims*, *Exposure*, *Benchmark tables* and *Rate tables*.
6. **Headless reports** — export PNG charts and a summary JSON to disk.
7. **Data loading** — reload a saved store later.

> Every page has a **“How to use this page”** box at the top.
"""
)

st.markdown("## What each page does")
_PAGE_MAP = [
    ("1_presets.py", "Presets: start from a ready-made assumptions file", "📋"),
    ("2_assumptions_editor.py", "Assumptions editor: window, targets, controls; save YAML", "⚙️"),
    ("3_data_generation.py", "Data generation: run the pipeline to build the dataset", "🚀"),
    ("4_ae_analysis.py", "A/E analysis: main view (incidence + IP termination A/E)", "📈"),
    ("5_analysis_claims.py", "Claims analysis: inspect individual claim records", "🧾"),
    ("6_analysis_exposure.py", "Exposure analysis: the policy book (demographics, lapse)", "👥"),
    ("7_analysis_rates.py", "Benchmark tables: expected-basis age/gender grid", "🔢"),
    ("8_rate_tables.py", "Rate tables: Layer A (actuals) and Layer B (expected)", "🗂️"),
    ("9_lapse.py", "Lapse model: view/switch the premium lapse model", "📉"),
    ("10_reports.py", "Headless reports: export PNG charts + summary JSON", "🖼️"),
    ("11_data_loading.py", "Data loading: reload a previously saved store", "📂"),
]
for page, label, icon in _PAGE_MAP:
    st.page_link(f"pages/{page}", label=label, icon=icon)

st.markdown("## Key concepts")
st.markdown(
    """
- **Benefits** — four lines: **Death**, **CI** (Critical Illness),
  **TPD** (Total Permanent Disability) and **IP** (Income Protection).
- **A/E (Actual ÷ Expected)** — ≈ **1.0** means the generated experience matches
  your assumptions; **> 1** = more claims than expected, **< 1** = fewer.
- **Layer A (base rates)** drives the *actuals*; **Layer B (actuarial
  assumptions)** drives the *expected* denominator. By default they are equal,
  so baseline A/E ≈ 1.
- **Controls** (drift / volatility / shocks / IP recovery) are date-bounded
  multipliers that touch *actuals only* — that is what makes their effect visible
  in A/E while the baseline stays at 1.
- **Determinism** — one RNG stream from a fixed seed (default 42): the same
  assumptions always reproduce the same output.
"""
)

st.divider()

views = active_views()
if views is None:
    st.info(
        "No dataset yet. Press **Generate now** in the sidebar, use the Data "
        "generation page, or load a saved store on Data loading."
    )
    st.stop()

metrics = st.columns(4)
for metric, benefit in zip(metrics, BenefitType, strict=True):
    entry = views.summary["benefits"][benefit.value]
    metric.metric(benefit.value, f"{entry['claims']:,}", f"A/E {entry['overall_ae']}")

benefit = benefit_selector("Chart benefit")
st.plotly_chart(ae_by_year_figure(views.ae[benefit], f"{benefit.value}: Actual / Expected by year"))

st.subheader("Run summary")
st.dataframe(summary_frame(views.summary))
