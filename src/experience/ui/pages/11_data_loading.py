"""Page: load a saved store from disk."""

from __future__ import annotations

import streamlit as st

from experience import ExperienceError
from experience.ui.store import STORE_DIR_KEY, active_views, summary_frame, views_from_store
from experience.ui.widgets.controls import render_page_guide, render_sidebar

render_sidebar()
st.title("Data loading")
render_page_guide("data_loading")
st.caption(
    "Loads a store previously written by `experience generate --out DIR` (or Save store above)."
)

path = st.text_input("Store directory", value="artifacts/store")
if st.button("Load store", type="primary"):
    if not path:
        st.warning("Enter a store directory first.")
    else:
        try:
            views_from_store(path)  # validates the store before activating it
        except (ExperienceError, OSError) as exc:
            st.error(f"Could not load store: {exc}")
        else:
            st.session_state[STORE_DIR_KEY] = path
            st.success(f"Loaded store from {path}")
            st.rerun()

views = active_views()
if views is not None:
    st.subheader("Loaded dataset")
    st.dataframe(summary_frame(views.summary))
