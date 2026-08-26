"""Page: benchmark (expected basis) tables per benefit."""

from __future__ import annotations

import streamlit as st

from experience.ui.store import require_views
from experience.ui.widgets.controls import benefit_selector, render_page_guide, render_sidebar

render_sidebar()
st.title("Benchmark tables")
render_page_guide("analysis_rates")
views = require_views()

benefit = benefit_selector("Benefit")
frame = views.benchmarks.get(benefit)
if frame is None or frame.empty:
    st.info(f"No benchmark built for {benefit.value} in this dataset.")
else:
    st.caption("The expected basis: age/gender grid used to compute A/E (from the store).")
    st.metric(f"{benefit.value} benchmark cells", f"{len(frame):,}")
    st.dataframe(frame)
