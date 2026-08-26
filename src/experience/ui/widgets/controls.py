"""Typed Streamlit controls for ``Assumptions``.

Every editor renders the segment list as an ``st.data_editor`` table with
add/remove rows and converts the rows back to the pydantic segment models.
There are no string-keyed controls: the UI speaks ``DriftSegment`` & co.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

import pandas as pd
import streamlit as st

from experience import (
    Assumptions,
    BenefitType,
    DiagnosisCategory,
    DriftSegment,
    RecoverySegment,
    ShockSegment,
    VolatilitySegment,
    list_presets,
    load_preset,
)
from experience.ui.store import (
    ASSUMPTIONS_KEY,
    clear_dataset,
    ensure_assumptions,
    run_generation,
)


def render_sidebar() -> None:
    """Shared sidebar (assumption source + quick actions). Called by every page."""
    assumptions = ensure_assumptions()
    with st.sidebar:
        st.subheader("Assumptions")
        options = ["(keep current)"] + list_presets()
        preset = st.selectbox("Preset", options, key="sidebar_preset")
        if st.button("Apply preset", key="sidebar_apply_preset") and preset != "(keep current)":
            st.session_state[ASSUMPTIONS_KEY] = load_preset(preset)
            st.rerun()
        st.caption(
            f"seed {assumptions.seed} | {assumptions.study_start} -> {assumptions.study_end}\n"
            f"{assumptions.n_policies:,} policies"
        )
        st.divider()
        st.caption("Quick actions")
        if st.button("Generate now", key="sidebar_generate"):
            run_generation(assumptions)
        if st.button("Clear dataset", key="sidebar_clear"):
            clear_dataset()


def benefit_selector(label: str = "Benefit") -> BenefitType:
    """Selectbox that returns a typed ``BenefitType`` member."""
    options = [benefit.value for benefit in BenefitType]
    return BenefitType(st.selectbox(label, options, key=f"benefit_selector_{label.lower()}"))


#: Per-page guidance shown in a "How to use this page" expander. Keys match the
#: page file basenames (without ``.py``). ``purpose`` is one sentence; ``steps``
#: are short how-to bullets rendered as markdown.
PAGE_GUIDES: dict[str, dict[str, Any]] = {
    "presets": {
        "purpose": "Start from a ready-made set of assumptions instead of editing every field.",
        "steps": [
            "Pick a preset from the dropdown — `baseline` is the clean default (no controls).",
            "Read the JSON summary to see what it changes (shocks, drift, recovery, lapse).",
            "Click **Use as session assumptions**, then go to *Data generation*.",
        ],
    },
    "assumptions_editor": {
        "purpose": "Fine-tune the assumptions that drive the simulation.",
        "steps": [
            "Set the **study window**, **number of policies**, and **expected basis**.",
            "Set **claim targets** — the claim count each benefit should hit (keeps A/E ≈ 1).",
            "Edit **control rows** (drift/vol/shocks/IP recovery) in the table, then **Apply**.",
            "Load/save YAML via **File I/O**; press **Apply** after each change (not auto-saved).",
        ],
    },
    "data_generation": {
        "purpose": "Run the deterministic pipeline to create the dataset you will analyse.",
        "steps": [
            "Tick **Quick run** for a fast 20,000-policy sample (untick for the full book).",
            "Click **Generate** — the whole page refreshes with the new result.",
            "Optionally **Save store** to disk to reload it later on *Data loading*.",
            "Generation is deterministic (fixed seed): same assumptions give the same output.",
        ],
    },
    "data_loading": {
        "purpose": "Reload a dataset saved with `experience generate --out DIR` (or *Save store*).",
        "steps": [
            "Enter the store directory (default `artifacts/store`).",
            "Click **Load store** — the analysis pages switch to the loaded data.",
        ],
    },
    "lapse": {
        "purpose": "Inspect (and switch on/off) the benefit-level premium lapse model.",
        "steps": [
            "View base annual lapse rates and multiplier maps (age, gender, occupation, smoker).",
            "Click **Disable lapse** / **Reset lapse to default** to change the model.",
            "The **Lapse outcomes** table shows how many policies lapsed in the current dataset.",
        ],
    },
    "rate_tables": {
        "purpose": "Read the two independent rate layers behind the simulation.",
        "steps": [
            "*Layer A (base rates)* drives **actuals**: incidence by age, occupation, recovery.",
            "*Layer B (actuarial assumptions)* drives the **expected** basis used for A/E.",
            "By default Layer B = Layer A, so baseline A/E ≈ 1. Diverge them to watch A/E move.",
        ],
    },
    "reports": {
        "purpose": "Export A/E charts (PNG), A/E tables (CSV) and a summary JSON.",
        "steps": [
            "Set the **output directory** (default `artifacts/report`).",
            "Click **Generate report** — PNG charts, CSV tables and `summary.json`.",
        ],
    },
    "ae_analysis": {
        "purpose": "The main view: Actual vs Expected (A/E) for incidence and IP termination.",
        "steps": [
            "Pick a **benefit** to see claim count and overall A/E (≈1.0 = matches assumptions).",
            "Read the charts: **A/E by year** (trend) and **A/E by age** (age gradient).",
            "The **Detail** table is the full age × gender × year grid.",
            "For **IP only**, termination A/E compares observed return-to-work rates vs assumed.",
        ],
    },
    "analysis_claims": {
        "purpose": "Inspect the individual claim records that were generated.",
        "steps": [
            "Pick a **benefit** to see its claim count and **outcome distribution**.",
            "Scroll **Claim records** for per-claim detail (diagnosis, onset, duration, reason).",
        ],
    },
    "analysis_exposure": {
        "purpose": "Inspect the policy book (exposure) that the claims were drawn from.",
        "steps": [
            "See the **policy count** and the **study window**.",
            "*Demographics* — gender, occupation, smoker, channel distributions.",
            "*Policy terms* — issue/expiry year profiles. *Lapse outcomes* / *Data* — raw frame.",
        ],
    },
    "analysis_rates": {
        "purpose": "View the benchmark (expected-basis) grid stored with the dataset.",
        "steps": [
            "Pick a **benefit** to see the age/gender benchmark cells used for its A/E.",
        ],
    },
}


def render_page_guide(key: str) -> None:
    """Show a “How to use this page” expander for the given page key."""
    guide = PAGE_GUIDES.get(key)
    if guide is None:
        return
    with st.expander("💡 How to use this page", expanded=True):
        st.markdown(f"**{guide['purpose']}**")
        for step in guide["steps"]:
            st.markdown(f"- {step}")


def _as_date(value: Any, default: date) -> date | None:
    """Coerce a data_editor cell (Timestamp/str/NaT) to a date, else None."""
    if isinstance(value, date):
        return value
    try:
        parsed = pd.to_datetime(value)
    except (ValueError, TypeError):
        return None
    if pd.isna(parsed):
        return default
    return parsed.date()


def _as_float(value: Any, default: float) -> float:
    """Coerce a data_editor cell to float, falling back to ``default``."""
    try:
        parsed = float(value)
    except (ValueError, TypeError):
        return default
    return default if pd.isna(parsed) else parsed


def _as_benefit(value: Any) -> BenefitType | None:
    """Coerce a cell to ``BenefitType`` (blank means 'all benefits')."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (ValueError, TypeError):
        pass
    text = str(value).strip()
    if not text:
        return None
    try:
        return BenefitType(text)
    except ValueError:
        return None


def _editor_frame(rows: list[dict[str, Any]], columns: list[str]) -> pd.DataFrame:
    """DataFrame for ``st.data_editor``; keeps column names when rows are empty."""
    if rows:
        return pd.DataFrame(rows)
    return pd.DataFrame(columns=columns)


def _window(row: Mapping[Any, Any], assumptions: Assumptions) -> tuple[date, date] | None:
    """Valid (start, end) window from a row, else None."""
    start = _as_date(row.get("start_date"), assumptions.study_start)
    end = _as_date(row.get("end_date"), assumptions.study_end)
    if start is None or end is None or end < start:
        return None
    return start, end


#: How one data_editor row is turned into a typed segment. Returns the segment
#: or None after showing a warning (invalid rows are skipped).
_RowParser = Callable[[Mapping[Any, Any], int], Any | None]


def _segment_editor(
    key: str,
    rows: list[dict[str, Any]],
    columns: list[str],
    parse_row: _RowParser,
) -> list[Any]:
    """st.data_editor skeleton shared by every segment editor."""
    edited = st.data_editor(
        _editor_frame(rows, columns),
        num_rows="dynamic",
        height=200,
        key=key,
    )
    segments: list[Any] = []
    for index, row in enumerate(edited.to_dict("records")):
        parsed = parse_row(row, index)
        if parsed is not None:
            segments.append(parsed)
    return segments


def _window_warning(label: str, index: int) -> None:
    st.warning(f"{label} row {index + 1}: needs a valid start <= end window.")


def drift_editor(assumptions: Assumptions) -> list[DriftSegment]:
    """Editable drift (trend) segments; returns the rows as typed segments."""
    rows = [
        {
            "start_date": pd.Timestamp(segment.start_date),
            "end_date": pd.Timestamp(segment.end_date),
            "benefit": segment.benefit.value if segment.benefit else "",
            "slope_per_year": segment.slope_per_year,
        }
        for segment in assumptions.drift
    ]

    def parse(row: Mapping[Any, Any], index: int) -> DriftSegment | None:
        window = _window(row, assumptions)
        if window is None:
            _window_warning("Drift", index)
            return None
        try:
            return DriftSegment(
                start_date=window[0],
                end_date=window[1],
                benefit=_as_benefit(row.get("benefit")),
                slope_per_year=_as_float(row.get("slope_per_year"), 0.0),
            )
        except ValueError as exc:
            st.warning(f"Drift row {index + 1}: {exc}")
            return None

    return _segment_editor(
        "drift_segments", rows, ["start_date", "end_date", "benefit", "slope_per_year"], parse
    )


def volatility_editor(assumptions: Assumptions) -> list[VolatilitySegment]:
    """Editable per-year volatility segments; returns typed segments."""
    rows = [
        {
            "start_date": pd.Timestamp(segment.start_date),
            "end_date": pd.Timestamp(segment.end_date),
            "benefit": segment.benefit.value if segment.benefit else "",
            "sigma": segment.sigma,
        }
        for segment in assumptions.volatility
    ]

    def parse(row: Mapping[Any, Any], index: int) -> VolatilitySegment | None:
        window = _window(row, assumptions)
        if window is None:
            _window_warning("Volatility", index)
            return None
        try:
            return VolatilitySegment(
                start_date=window[0],
                end_date=window[1],
                benefit=_as_benefit(row.get("benefit")),
                sigma=_as_float(row.get("sigma"), 0.0),
            )
        except ValueError as exc:
            st.warning(f"Volatility row {index + 1}: {exc}")
            return None

    return _segment_editor(
        "volatility_segments", rows, ["start_date", "end_date", "benefit", "sigma"], parse
    )


def _factors_from_row(row: Mapping[Any, Any], keys: dict[Any, Any]) -> dict[Any, float]:
    """Non-neutral (factor != 1.0) values from a factor row."""
    return {
        key: _as_float(row.get(label), 1.0)
        for label, key in keys.items()
        if _as_float(row.get(label), 1.0) != 1.0
    }


def shocks_editor(assumptions: Assumptions) -> list[ShockSegment]:
    """Editable named shocks (per-benefit factors); returns typed segments."""
    benefit_keys = {benefit.value: benefit for benefit in BenefitType}
    rows = [
        {
            "name": segment.name,
            "start_date": pd.Timestamp(segment.start_date),
            "end_date": pd.Timestamp(segment.end_date),
            **{label: segment.factors.get(key, 1.0) for label, key in benefit_keys.items()},
        }
        for segment in assumptions.shocks
    ]
    columns = ["name", "start_date", "end_date", *benefit_keys]

    def parse(row: Mapping[Any, Any], index: int) -> ShockSegment | None:
        name = str(row.get("name") or "").strip()
        window = _window(row, assumptions)
        if not name or window is None:
            st.warning(f"Shock row {index + 1}: needs a name and a valid start <= end window.")
            return None
        try:
            return ShockSegment(
                name=name,
                start_date=window[0],
                end_date=window[1],
                factors=_factors_from_row(row, benefit_keys),
            )
        except ValueError as exc:
            st.warning(f"Shock row {index + 1}: {exc}")
            return None

    return _segment_editor("shock_segments", rows, columns, parse)


def recovery_editor(assumptions: Assumptions) -> list[RecoverySegment]:
    """Editable IP recovery segments (per-diagnosis factors); typed segments."""
    diagnosis_keys = {diagnosis.value: diagnosis for diagnosis in DiagnosisCategory}
    rows = [
        {
            "start_date": pd.Timestamp(segment.start_date),
            "end_date": pd.Timestamp(segment.end_date),
            **{label: segment.factors.get(key, 1.0) for label, key in diagnosis_keys.items()},
        }
        for segment in assumptions.ip_recovery
    ]
    columns = ["start_date", "end_date", *diagnosis_keys]

    def parse(row: Mapping[Any, Any], index: int) -> RecoverySegment | None:
        window = _window(row, assumptions)
        if window is None:
            _window_warning("Recovery", index)
            return None
        try:
            return RecoverySegment(
                start_date=window[0],
                end_date=window[1],
                factors=_factors_from_row(row, diagnosis_keys),
            )
        except ValueError as exc:
            st.warning(f"Recovery row {index + 1}: {exc}")
            return None

    return _segment_editor("recovery_segments", rows, columns, parse)
