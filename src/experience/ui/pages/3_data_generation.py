"""Page: data generation (run the deterministic pipeline)."""

from __future__ import annotations

import streamlit as st

from experience import ExperienceError, make_output_dir, save_store
from experience.ui.store import ensure_assumptions, run_generation, summary_frame
from experience.ui.widgets.controls import render_page_guide, render_sidebar

render_sidebar()
st.title("Data generation")
render_page_guide("data_generation")
st.caption(
    "Runs the deterministic pipeline for the current assumptions (sidebar). "
    "Same seed implies identical output."
)

assumptions = ensure_assumptions()
quick = st.checkbox(
    "Quick run (20,000 policies instead of full size)",
    value=assumptions.n_policies > 20_000,
    help="Small runs finish in seconds; ideal for exploring controls.",
)
if st.button("Generate", type="primary"):
    target = assumptions.model_copy(update={"n_policies": 20_000}) if quick else assumptions
    run_generation(target)

result = st.session_state.get("result")
if result is not None:
    st.subheader("Summary")
    st.dataframe(summary_frame(result.summary))

    st.subheader("Save store")
    base_dir = st.text_input("Output directory", value="artifacts/store")
    if st.button("Save store"):
        try:
            preset = st.session_state.get("sidebar_preset", "")
            preset = None if preset in ("", "(keep current)") else preset
            out_dir = make_output_dir(base_dir, assumptions, preset)
            save_store(result.store, out_dir)
            st.success(f"Store saved to {out_dir}")
        except ExperienceError as exc:
            st.error(f"Could not save store: {exc}")
