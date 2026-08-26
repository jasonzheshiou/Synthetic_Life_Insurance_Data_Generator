"""Page: headless reports (PNG charts, A/E CSV tables, summary JSON on disk)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from experience import ExperienceError, make_output_dir
from experience.ui.store import ensure_assumptions, run_generation
from experience.ui.widgets.controls import render_page_guide, render_sidebar

render_sidebar()
st.title("Headless reports")
render_page_guide("reports")
st.caption(
    "Re-runs the pipeline for the current assumptions and writes per-benefit A/E "
    "charts (PNG), A/E tables (CSV) and a summary JSON to the output directory."
)

assumptions = ensure_assumptions()
base_dir = st.text_input("Output directory", value="artifacts/report")
quick = st.checkbox("Quick run (20,000 policies)", value=True)

with st.expander("Generate report now"):
    if st.button("Generate report", type="primary"):
        target = assumptions.model_copy(update={"n_policies": 20_000}) if quick else assumptions
        try:
            preset = st.session_state.get("sidebar_preset", "")
            preset = None if preset in ("", "(keep current)") else preset
            out = make_output_dir(base_dir, target, preset)
            run_generation(target, report_dir=out)
            st.session_state["report_dir"] = str(out)
        except ExperienceError as exc:
            st.error(f"Report generation failed: {exc}")
        else:
            st.success(f"Report written to {out}")

directory = Path(st.session_state.get("report_dir", base_dir))
if directory.exists():
    files = sorted(path.name for path in directory.iterdir() if path.is_file())
    st.subheader("Files")
    st.dataframe(pd.DataFrame({"File": files}))
    for name in files:
        path = directory / name
        if name.endswith(".png"):
            st.image(str(path), caption=name)
        elif name.endswith(".json"):
            st.json(json.loads(path.read_text(encoding="utf-8")))
        elif name.endswith(".csv"):
            st.caption(name)
            st.dataframe(pd.read_csv(path))
else:
    st.info("No report directory yet - generate one above.")
