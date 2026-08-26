"""Page: A/E analysis (incidence by age/gender/year + IP termination)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from experience import BenefitType, overall_termination_ae
from experience.ui.store import ae_by_year_figure, require_views
from experience.ui.widgets.controls import benefit_selector, render_page_guide, render_sidebar

render_sidebar()
st.title("A/E analysis")
render_page_guide("ae_analysis")
views = require_views()

benefit = benefit_selector("Benefit")
table = views.ae[benefit]
entry = views.summary["benefits"][benefit.value]

col1, col2 = st.columns(2)
col1.metric(f"{benefit.value} claims", f"{entry['claims']:,}")
col2.metric("Overall A/E", entry["overall_ae"])

st.plotly_chart(ae_by_year_figure(table, f"{benefit.value}: A/E by year"))

st.subheader("A/E by age")
by_age = table.groupby("Age", as_index=False)[["Actual", "Expected"]].sum()
by_age["AE"] = by_age["Actual"] / by_age["Expected"].replace(0, pd.NA)
st.line_chart(by_age.set_index("Age")["AE"])

st.subheader("Detail (age x gender x year)")
st.dataframe(table)

term = views.termination_ae.get(BenefitType.IP)
if term is not None and not term.empty:
    st.divider()
    st.subheader("IP termination (recovery) A/E")
    st.metric("Overall termination A/E", round(overall_termination_ae(term), 4))
    st.dataframe(term)
