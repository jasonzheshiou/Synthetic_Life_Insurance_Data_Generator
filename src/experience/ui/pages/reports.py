"""Page: headless reports (matplotlib PNG charts + summary JSON on disk)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from experience import ExperienceError
from experience.ui.store import ensure_assumptions, run_generation
from experience.ui.widgets.controls import render_sidebar

render_sidebar()
st.title("Headless reports")
st.caption(
    "Re-runs the pipeline for the current assumptions and writes per-benefit A/E "
    "charts (PNG) plus a summary JSON to the output directory."
)

assumptions = ensure_assumptions()
out_dir = st.text_input("Output directory", value="artifacts/report")
quick = st.checkbox("Quick run (20,000 policies)", value=True)

with st.expander("Generate report now"):
    if st.button("Generate report", type="primary"):
        target = assumptions.model_copy(update={"n_policies": 20_000}) if quick else assumptions
        try:
            run_generation(target, report_dir=out_dir)
        except ExperienceError as exc:
            st.error(f"Report generation failed: {exc}")
        else:
            st.success(f"Report written to {out_dir}")

directory = Path(out_dir)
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
else:
    st.info("No report directory yet - generate one above.")
