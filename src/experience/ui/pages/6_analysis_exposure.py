"""Page: exposure (policy book) analysis."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from experience.ui.store import lapse_outcomes, require_views
from experience.ui.widgets.controls import render_page_guide, render_sidebar

render_sidebar()
st.title("Exposure analysis")
render_page_guide("analysis_exposure")
views = require_views()
exposure = views.exposure

col1, col2 = st.columns(2)
col1.metric("Policies", f"{len(exposure):,}")
col2.metric(
    "Study window",
    f"{views.assumptions.study_start} to {views.assumptions.study_end}",
)

tab_demo, tab_terms, tab_lapse, tab_data = st.tabs(
    ["Demographics", "Policy terms", "Lapse outcomes", "Data"]
)

with tab_demo:
    cols = st.columns(2)
    for col, column in zip(cols, ["gender", "occupation_class"], strict=True):
        col.bar_chart(exposure[column].value_counts())
    cols = st.columns(2)
    for col, column in zip(cols, ["smoker_status", "distribution_channel"], strict=True):
        col.bar_chart(exposure[column].value_counts())

with tab_terms:
    issue_year = pd.to_datetime(exposure["policy_issue_date"]).dt.year
    expiry_year = pd.to_datetime(exposure["policy_expiry_date"]).dt.year
    st.subheader("Issue year")
    st.bar_chart(issue_year.value_counts().sort_index())
    st.subheader("Expiry year")
    st.bar_chart(expiry_year.value_counts().sort_index())

with tab_lapse:
    st.dataframe(lapse_outcomes(exposure))

with tab_data:
    st.dataframe(exposure)
