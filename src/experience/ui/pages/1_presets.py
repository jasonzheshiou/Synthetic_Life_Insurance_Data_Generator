"""Page: presets (ready-made assumption files)."""

from __future__ import annotations

import streamlit as st

from experience import BenefitType, ExperienceError, list_presets, load_preset
from experience.ui.store import ASSUMPTIONS_KEY
from experience.ui.widgets.controls import render_page_guide, render_sidebar

PRESET_NOTES = {
    "baseline": "Defaults: seed 42, no controls, lapse enabled.",
    "covid": "Death shock x1.15 over 2020-2022.",
    "mental_health_stress": "IP drift +0.05/yr since 2019; Mental Health recovery x1.5.",
    "custom": "Commented template: every field at its default.",
    "standard_mortality": "Layer B only: Death table ~10% lighter, calibration off (A/E != 1).",
}

render_sidebar()
st.title("Presets")
render_page_guide("presets")
st.caption("Registered assumption files under `presets/` (see `experience list-presets`).")

selection = st.selectbox("Preset", list_presets())
st.caption(PRESET_NOTES.get(selection, ""))

try:
    preset = load_preset(selection)
except ExperienceError as exc:
    st.error(str(exc))
else:
    st.json(
        {
            "seed": preset.seed,
            "n_policies": preset.n_policies,
            "targets": {benefit.value: preset.targets[benefit] for benefit in BenefitType},
            "drift_segments": len(preset.drift),
            "volatility_segments": len(preset.volatility),
            "shocks": [shock.name for shock in preset.shocks],
            "ip_recovery_segments": len(preset.ip_recovery),
            "lapse": "enabled" if preset.lapse is not None else "disabled",
            "expected_basis": preset.expected_basis,
        }
    )
    if st.button("Use as session assumptions", type="primary"):
        st.session_state[ASSUMPTIONS_KEY] = preset
        st.rerun()
