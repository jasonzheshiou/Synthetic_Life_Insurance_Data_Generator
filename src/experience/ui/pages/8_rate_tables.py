"""Page: rate tables (Layer A generation basis + Layer B actuarial assumptions)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from experience import BenefitType, DiagnosisCategory
from experience.ui.store import ensure_assumptions
from experience.ui.widgets.controls import render_page_guide, render_sidebar


def _age_table(tables: dict[BenefitType, dict[int, float]]) -> pd.DataFrame:
    """Pivot incidence age tables to benefit rows x age columns."""
    return pd.DataFrame({benefit.value: table for benefit, table in tables.items()}).T


render_sidebar()
st.title("Rate tables")
render_page_guide("rate_tables")
assumptions = ensure_assumptions()

tab_a, tab_b = st.tabs(["Layer A: generation basis", "Layer B: actuarial assumptions"])

with tab_a:
    base = assumptions.base_rates
    st.subheader("Incidence rates per 1,000 exposed person-years")
    st.dataframe(_age_table(base.incidence_age_tables))

    st.subheader("Default rates (ages outside a table)")
    st.dataframe(
        pd.DataFrame(
            {
                "Benefit": [benefit.value for benefit in BenefitType],
                "Rate": [
                    base.incidence_default_rates.get(benefit, float("nan"))
                    for benefit in BenefitType
                ],
            }
        )
    )
    st.caption("Death has no default rate — its table is interpolated between ages instead.")

    st.subheader("Gender factors (female / male)")
    st.dataframe(
        pd.DataFrame(
            {
                "Benefit": [benefit.value for benefit in BenefitType],
                "Factor": [base.gender_factors[benefit] for benefit in BenefitType],
            }
        )
    )

    st.subheader("Occupation classes")
    occupation = pd.DataFrame(
        [
            {
                "Class": name,
                "Weight": spec.weight,
                **{
                    benefit.value: getattr(spec, f"{benefit.value.lower()}_mult")
                    for benefit in BenefitType
                },
            }
            for name, spec in base.occupation_classes.items()
        ]
    )
    st.dataframe(occupation)

    curves = base.base_recovery_curves.get(BenefitType.IP)
    if curves:
        st.subheader("Base IP monthly recovery curves (by diagnosis)")
        st.dataframe(
            pd.DataFrame({diagnosis.value: values for diagnosis, values in curves.items()})
        )

with tab_b:
    act = assumptions.actuarial_assumptions
    st.caption(f"calibrate_to_target = {act.calibrate_to_target}")

    st.subheader("Expected incidence rates per 1,000 exposed person-years")
    st.dataframe(_age_table(act.expected_incidence_age_tables))

    st.subheader("Occupation multipliers")
    multipliers = pd.DataFrame(
        {
            name: {benefit.value: mults[benefit] for benefit in BenefitType}
            for name, mults in act.occupation_multipliers.items()
        }
    ).T
    st.dataframe(multipliers)

    act_curves = act.assumed_recovery_curves.get(BenefitType.IP)
    if act_curves:
        st.subheader("Assumed IP monthly recovery curves (by diagnosis)")
        st.dataframe(
            pd.DataFrame({diagnosis.value: values for diagnosis, values in act_curves.items()})
        )

    st.caption("Diagnosis categories: " + ", ".join(d.value for d in DiagnosisCategory))
