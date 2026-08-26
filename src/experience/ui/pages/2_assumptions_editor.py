"""Page: assumptions editor (typed controls for every Assumptions field)."""

from __future__ import annotations

import streamlit as st

from experience import BenefitType, ExperienceError, load_assumptions, save_assumptions
from experience.ui.store import ASSUMPTIONS_KEY, ensure_assumptions
from experience.ui.widgets.controls import (
    drift_editor,
    recovery_editor,
    render_page_guide,
    render_sidebar,
    shocks_editor,
    volatility_editor,
)

render_sidebar()
st.title("Assumptions editor")
render_page_guide("assumptions_editor")
assumptions = ensure_assumptions()

with st.expander("Study & policies", expanded=True):
    seed = st.number_input("Seed", value=assumptions.seed, step=1)
    start = st.date_input("Study start", assumptions.study_start)
    end = st.date_input("Study end", assumptions.study_end)
    n_policies = st.number_input(
        "Number of policies", value=assumptions.n_policies, min_value=100, step=1_000
    )
    expected_basis = st.selectbox(
        "Expected basis",
        ["investigation", "auto_calibrate"],
        index=0 if assumptions.expected_basis == "investigation" else 1,
    )
    if st.button("Apply study settings"):
        st.session_state[ASSUMPTIONS_KEY] = assumptions.model_copy(
            update={
                "seed": seed,
                "study_start": start,
                "study_end": end,
                "n_policies": int(n_policies),
                "expected_basis": expected_basis,
            }
        )
        st.rerun()

with st.expander("Claim targets", expanded=True):
    cols = st.columns(4)
    values = []
    for col, benefit in zip(cols, BenefitType, strict=True):
        values.append(
            col.number_input(
                benefit.value, value=assumptions.targets[benefit], min_value=0, step=50
            )
        )
    if st.button("Apply targets"):
        targets = {benefit: int(values[index]) for index, benefit in enumerate(BenefitType)}
        st.session_state[ASSUMPTIONS_KEY] = assumptions.model_copy(update={"targets": targets})
        st.rerun()

with st.expander(f"Drift segments ({len(assumptions.drift)})", expanded=True):
    st.caption("Rows can be added/removed in the table; blank benefit applies to all benefits.")
    drift = drift_editor(assumptions)
    if st.button("Apply drift"):
        st.session_state[ASSUMPTIONS_KEY] = assumptions.model_copy(update={"drift": drift})
        st.rerun()

with st.expander(f"Volatility segments ({len(assumptions.volatility)})", expanded=True):
    volatility = volatility_editor(assumptions)
    if st.button("Apply volatility"):
        st.session_state[ASSUMPTIONS_KEY] = assumptions.model_copy(
            update={"volatility": volatility}
        )
        st.rerun()

with st.expander(f"Shock segments ({len(assumptions.shocks)})", expanded=True):
    st.caption("Factor 1.0 is neutral (ignored); use e.g. 1.15 for a 15% spike.")
    shocks = shocks_editor(assumptions)
    if st.button("Apply shocks"):
        st.session_state[ASSUMPTIONS_KEY] = assumptions.model_copy(update={"shocks": shocks})
        st.rerun()

with st.expander(f"IP recovery segments ({len(assumptions.ip_recovery)})", expanded=True):
    recovery = recovery_editor(assumptions)
    if st.button("Apply IP recovery"):
        st.session_state[ASSUMPTIONS_KEY] = assumptions.model_copy(update={"ip_recovery": recovery})
        st.rerun()

with st.expander("File I/O"):
    col1, col2 = st.columns(2)
    path_in = col1.text_input("Load from file", placeholder="path/to/assumptions.yaml")
    if col1.button("Load file"):
        if not path_in:
            st.warning("Enter a file path first.")
        else:
            try:
                st.session_state[ASSUMPTIONS_KEY] = load_assumptions(path_in)
                st.rerun()
            except ExperienceError as exc:
                st.error(f"Could not load assumptions: {exc}")
    path_out = col2.text_input("Save to file", placeholder="path/to/assumptions.yaml")
    if col2.button("Save file"):
        if not path_out:
            st.warning("Enter a file path first.")
        else:
            try:
                save_assumptions(assumptions, path_out)
                st.success(f"Assumptions saved to {path_out}")
            except ExperienceError as exc:
                st.error(f"Could not save assumptions: {exc}")
