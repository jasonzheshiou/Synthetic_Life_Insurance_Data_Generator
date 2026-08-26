"""Page: claim-level analysis (per-benefit claim frames)."""

from __future__ import annotations

import streamlit as st

from experience.ui.store import require_views
from experience.ui.widgets.controls import benefit_selector, render_page_guide, render_sidebar

render_sidebar()
st.title("Claims analysis")
render_page_guide("analysis_claims")
views = require_views()

benefit = benefit_selector("Benefit")
frame = views.claims[benefit]

st.metric(f"{benefit.value} claims", f"{len(frame):,}")

if not frame.empty and "claim_outcome" in frame.columns:
    st.subheader("Outcome distribution")
    st.bar_chart(frame["claim_outcome"].value_counts())

st.subheader("Claim records")
st.dataframe(frame)
