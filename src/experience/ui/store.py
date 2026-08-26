"""Presentational views for the UI (DataStore / PipelineResult -> display data).

Hard rule (REMAINING-WORK.md section 3): no actuarial logic in this module.
Frames and A/E tables are exactly what the application computed; the only
extra work is presentation-level reshaping (e.g. grouping by year for charts).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from experience import (
    Assumptions,
    BenefitType,
    DataStore,
    ExperienceError,
    PipelineResult,
    compute_ae,
    compute_termination_ae,
    load_assumptions_from_store,
    load_store,
    overall_ae,
    overall_termination_ae,
    run_pipeline,
)

ASSUMPTIONS_KEY = "assumptions"
RESULT_KEY = "result"
RESULT_ASSUMPTIONS_KEY = "result_assumptions"
STORE_DIR_KEY = "store_dir"


@dataclass(frozen=True)
class UiViews:
    """One active dataset and everything the pages display about it."""

    assumptions: Assumptions
    exposure: pd.DataFrame
    claims: dict[BenefitType, pd.DataFrame]
    benchmarks: dict[BenefitType, pd.DataFrame]
    ae: dict[BenefitType, pd.DataFrame]
    termination_ae: dict[BenefitType, pd.DataFrame]
    summary: dict[str, Any]


def claims_frames(store: DataStore) -> dict[BenefitType, pd.DataFrame]:
    """Claims frames keyed by benefit, in enum order."""
    return {benefit: store.claims(benefit) for benefit in BenefitType}


def summary_frame(summary: dict[str, Any]) -> pd.DataFrame:
    """Benefit / Claims / Overall A/E display frame from a run summary dict."""
    rows = [
        {
            "Benefit": benefit.value,
            "Claims": summary["benefits"][benefit.value]["claims"],
            "Overall A/E": summary["benefits"][benefit.value]["overall_ae"],
        }
        for benefit in BenefitType
    ]
    return pd.DataFrame(rows)


def lapse_outcomes(exposure: pd.DataFrame) -> pd.DataFrame:
    """Per-benefit Held / Lapsed / Rate display frame from an exposure frame."""
    rows = []
    for benefit in BenefitType:
        key = benefit.value.lower()
        held = int(exposure[f"has_{key}"].sum())
        lapsed = int(exposure[f"{key}_lapse_date"].notna().sum())
        rows.append(
            {
                "Benefit": benefit.value,
                "Held": held,
                "Lapsed": lapsed,
                "Rate": round(lapsed / held, 4) if held else 0.0,
            }
        )
    return pd.DataFrame(rows)


def build_summary(
    store: DataStore,
    ae: dict[BenefitType, pd.DataFrame],
    termination_ae: dict[BenefitType, pd.DataFrame],
) -> dict[str, Any]:
    """Small per-benefit summary (claim counts + overall A/E) for display."""
    frames = claims_frames(store)
    summary: dict[str, Any] = {"n_policies": int(len(store.exposure)), "benefits": {}}
    for benefit in BenefitType:
        table = ae[benefit]
        entry: dict[str, Any] = {
            "claims": int(len(frames[benefit])),
            "overall_ae": round(overall_ae(table), 4) if len(table) else None,
        }
        term = termination_ae.get(benefit)
        if term is not None and not term.empty:
            entry["overall_termination_ae"] = round(overall_termination_ae(term), 4)
        summary["benefits"][benefit.value] = entry
    return summary


def views_from_result(result: PipelineResult, assumptions: Assumptions) -> UiViews:
    """Views from a pipeline run kept in the current session."""
    return UiViews(
        assumptions=assumptions,
        exposure=result.store.exposure,
        claims=claims_frames(result.store),
        benchmarks=result.store.benchmarks,
        ae=result.ae,
        termination_ae=result.termination_ae,
        summary=result.summary,
    )


def views_from_store(directory: str | Path) -> UiViews:
    """Views from a saved store; A/E computed once via the public analysis API."""
    store = load_store(directory)
    assumptions = load_assumptions_from_store(directory)
    ae = compute_ae(store, assumptions)
    termination_ae = compute_termination_ae(store, assumptions)
    return UiViews(
        assumptions=assumptions,
        exposure=store.exposure,
        claims=claims_frames(store),
        benchmarks=store.benchmarks,
        ae=ae,
        termination_ae=termination_ae,
        summary=build_summary(store, ae, termination_ae),
    )


def ensure_assumptions() -> Assumptions:
    """The session's current assumptions (default on first access)."""
    if ASSUMPTIONS_KEY not in st.session_state:
        st.session_state[ASSUMPTIONS_KEY] = Assumptions()
    return st.session_state[ASSUMPTIONS_KEY]


def run_generation(
    assumptions: Assumptions, report_dir: str | Path | None = None
) -> PipelineResult:
    """Run the deterministic pipeline and keep the result in the session."""
    with st.spinner("Running deterministic pipeline (fixed seed)..."):
        result = run_pipeline(assumptions, report_dir=report_dir)
    st.session_state[RESULT_KEY] = result
    st.session_state[RESULT_ASSUMPTIONS_KEY] = assumptions
    total_claims = sum(len(frame) for frame in claims_frames(result.store).values())
    st.success(f"Generated {total_claims:,} claims.")
    return result


def clear_dataset() -> None:
    """Drop the in-session result and any loaded store."""
    st.session_state.pop(RESULT_KEY, None)
    st.session_state.pop(RESULT_ASSUMPTIONS_KEY, None)
    st.session_state.pop(STORE_DIR_KEY, None)


def active_views() -> UiViews | None:
    """Current dataset: the newest session result, else the last loaded store."""
    if RESULT_KEY in st.session_state:
        return views_from_result(
            st.session_state[RESULT_KEY], st.session_state[RESULT_ASSUMPTIONS_KEY]
        )
    if STORE_DIR_KEY in st.session_state:
        directory = st.session_state[STORE_DIR_KEY]
        try:
            return views_from_store(directory)
        except ExperienceError as exc:
            st.error(f"Could not load store from {directory}: {exc}")
            st.session_state.pop(STORE_DIR_KEY, None)
    return None


def require_views() -> UiViews:
    """``active_views`` or stop the page with a friendly hint."""
    views = active_views()
    if views is None:
        st.info(
            "No dataset yet. Press **Generate now** in the sidebar, generate on the "
            "Data generation page, or load a saved store on Data loading."
        )
        st.stop()
    return views


def ae_by_year_figure(ae_table: pd.DataFrame, title: str) -> go.Figure:
    """A/E line by year: presentation aggregation of the computed A/E table."""
    by_year = ae_table.groupby("Year", as_index=False)[["Actual", "Expected"]].sum()
    by_year["AE"] = by_year["Actual"] / by_year["Expected"].replace(0, pd.NA)
    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=by_year["Year"].astype(int),
            y=by_year["AE"],
            mode="lines+markers",
            name="A/E",
        )
    )
    figure.add_hline(y=1.0, line_dash="dot", line_color="grey")
    figure.update_layout(title=title, xaxis_title="Year", yaxis_title="A/E", height=380)
    return figure
