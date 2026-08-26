"""Life Insurance Experience - Streamlit dashboard (main page).

Thin wrapper over the ``experience`` application: this page only presents
``PipelineResult`` / ``DataStore`` data; no actuarial logic lives here.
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


def main() -> None:
    st.set_page_config(page_title="Life Insurance Experience", layout="wide")
    render_sidebar()
    st.title("Life Insurance Experience")
    st.caption("Deterministic claims-experience studio. Pick a preset, generate, explore.")

    views = active_views()
    if views is None:
        st.info(
            "No dataset yet. Press **Generate now** in the sidebar, use the Data "
            "generation page, or load a saved store on Data loading."
        )
        return

    metrics = st.columns(4)
    for metric, benefit in zip(metrics, BenefitType, strict=True):
        entry = views.summary["benefits"][benefit.value]
        metric.metric(benefit.value, f"{entry['claims']:,}", f"A/E {entry['overall_ae']}")

    benefit = benefit_selector("Chart benefit")
    st.plotly_chart(
        ae_by_year_figure(views.ae[benefit], f"{benefit.value}: Actual / Expected by year")
    )

    st.subheader("Run summary")
    st.dataframe(summary_frame(views.summary))


main()
