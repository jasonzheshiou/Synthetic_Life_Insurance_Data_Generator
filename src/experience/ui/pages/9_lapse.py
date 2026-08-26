"""Page: lapse model (benefit-level premium lapse)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from experience import DEFAULT_LAPSE_MODEL, BenefitType
from experience.ui.store import ASSUMPTIONS_KEY, active_views, ensure_assumptions, lapse_outcomes
from experience.ui.widgets.controls import render_page_guide, render_sidebar

render_sidebar()
st.title("Lapse model")
render_page_guide("lapse")
assumptions = ensure_assumptions()
lapse = assumptions.lapse

if lapse is None:
    st.warning("Lapse is disabled for the current assumptions.")
    if st.button("Enable default lapse model"):
        st.session_state[ASSUMPTIONS_KEY] = assumptions.model_copy(
            update={"lapse": DEFAULT_LAPSE_MODEL}
        )
        st.rerun()
    st.stop()

col1, col2 = st.columns(2)
col1.metric("Stepped floor", lapse.floors.stepped)
col2.metric("Level floor", lapse.floors.level)

st.subheader("Base annual lapse rates")
st.dataframe(pd.DataFrame({"Stepped": lapse.base_rates_stepped, "Level": lapse.base_rates_level}))

st.subheader("Multiplier maps")
pairs = [
    ("Age", lapse.age_mult),
    ("Gender", lapse.gender_mult),
    ("Occupation bucket", lapse.occupation_mult),
    ("Smoker", lapse.smoker_mult),
    ("Channel", lapse.channel_mult),
    ("Super", lapse.super_mult),
    ("Premium type", lapse.premium_mult),
]
st.dataframe(pd.concat({label: pd.Series(mapping) for label, mapping in pairs}))

st.subheader("Benefit multipliers")
st.dataframe(
    pd.DataFrame(
        {
            "Benefit": [benefit.value for benefit in BenefitType],
            "Mult": [lapse.benefit_mult[benefit] for benefit in BenefitType],
        }
    )
)

if st.button("Disable lapse"):
    st.session_state[ASSUMPTIONS_KEY] = assumptions.model_copy(update={"lapse": None})
    st.rerun()
if st.button("Reset lapse to default"):
    st.session_state[ASSUMPTIONS_KEY] = assumptions.model_copy(
        update={"lapse": DEFAULT_LAPSE_MODEL}
    )
    st.rerun()

views = active_views()
if views is not None:
    st.divider()
    st.subheader("Lapse outcomes in the current dataset")
    st.dataframe(lapse_outcomes(views.exposure))
