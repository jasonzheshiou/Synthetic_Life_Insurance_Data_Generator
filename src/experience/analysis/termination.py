"""Termination (recovery) experience A/E for IP claims.

Incidence A/E (``ae.compute_ae``) measures new-claim counts against base rates.
This module measures the *continuation* side for the one benefit that has it —
Income Protection: observed monthly recovery/return-to-work rates of open claims,
compared against the assumed recovery-rate curves in the actuarial assumption
layer, so that the ``ip_recovery`` control is observable as an A/E deviation
(approximately equal to the applied factor) while the baseline stays at 1.0 by
construction — the same design philosophy as incidence A/E (the assumed basis
deliberately excludes user controls).

Death, CI and TPD have no termination model: Death is terminal, CI and TPD are
single-event (permanent) claims, so they carry no recovery-rate curves and no
termination A/E table.

Exposure convention: a claim with final duration d months was open during
duration months 0..d-1 (one exposure each); a recovery contributes one event in
month d-1. Claims still open at study end contribute exposures only, and claims
stopped at the maximum benefit period are not recoveries. Because capped claims
carry duration = max regardless of when observation ended, exposure is
additionally restricted to months actually observable: onset + m*30 days must be
before study_end (the same condition the simulation uses).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from experience.assumptions.model import Assumptions
from experience.domain.constants import MAX_CLAIM_DURATION_MONTHS
from experience.domain.datastore import DataStore
from experience.domain.enums import BenefitType
from experience.domain.errors import AnalysisError

#: Benefits that simulate month-by-month termination with recovery curves.
TERMINATION_BENEFITS: tuple[BenefitType, ...] = (BenefitType.IP,)

#: termination_reason value that marks a recovery (return to work).
_RECOVERED_LABEL: dict[BenefitType, str] = {
    BenefitType.IP: "Recovery/Return to Work",
}

TERMINATION_AE_COLUMNS = [
    "Diagnosis",
    "DurationMonth",
    "Exposed",
    "Recovered",
    "ObservedRate",
    "AssumedRate",
    "AE",
]


def compute_termination_ae(
    store: DataStore, assumptions: Assumptions
) -> dict[BenefitType, pd.DataFrame]:
    """Observed vs assumed monthly recovery rates for IP claims.

    Args:
        store: validated DataStore from one pipeline run.
        assumptions: the configuration used to build ``store`` (study window).

    Returns:
        Per-benefit DataFrame with columns Diagnosis/DurationMonth/Exposed/
        Recovered/ObservedRate/AssumedRate/AE, grouped by diagnosis category and
        duration month (0-based). AE is NaN where AssumedRate == 0. Zero-exposure
        cells are omitted.
    """
    return {b: _compute_one(b, store, assumptions) for b in TERMINATION_BENEFITS}


def _empty_table() -> pd.DataFrame:
    return pd.DataFrame(columns=TERMINATION_AE_COLUMNS)


def _compute_one(benefit: BenefitType, store: DataStore, assumptions: Assumptions) -> pd.DataFrame:
    claims = store.claims(benefit)
    if claims.empty:
        return _empty_table()

    durations = claims["claim_duration_months"].to_numpy(dtype=np.int64)
    recovered = (claims["termination_reason"] == _RECOVERED_LABEL[benefit]).to_numpy()
    cats = np.array([str(c) for c in claims["primary_diagnosis_category"].to_numpy()])

    # Months actually observable per claim: onset + m*30 days < study_end, the
    # same condition the termination simulation uses (capped/open claims carry
    # duration = max and would otherwise over-count exposure past study end).
    onsets = pd.to_datetime(claims["claim_onset_date"]).to_numpy()
    study_end_d = np.datetime64(assumptions.study_end.isoformat())
    month_starts = onsets[:, None] + np.arange(MAX_CLAIM_DURATION_MONTHS)[None, :] * np.timedelta64(
        30, "D"
    )
    observable = month_starts < study_end_d

    table = assumptions.actuarial_assumptions.assumed_recovery_curves[benefit]
    records: list[dict] = []
    for diagnosis, curve in table.items():
        diag_mask = cats == str(diagnosis.value)
        if not diag_mask.any():
            continue
        d = durations[diag_mask]
        r = recovered[diag_mask]
        obs = observable[diag_mask]
        last = len(curve) - 1
        for m in range(MAX_CLAIM_DURATION_MONTHS):
            exposed = int((obs[:, m] & (d > m)).sum())
            if exposed == 0:
                continue
            rec_m = int(((d == m + 1) & r).sum())
            assumed = float(curve[min(m, last)])
            observed = rec_m / exposed
            records.append(
                {
                    "Diagnosis": str(diagnosis.value),
                    "DurationMonth": m,
                    "Exposed": exposed,
                    "Recovered": rec_m,
                    "ObservedRate": observed,
                    "AssumedRate": assumed,
                    "AE": observed / assumed if assumed > 0 else np.nan,
                }
            )
    return pd.DataFrame(records, columns=TERMINATION_AE_COLUMNS)


def overall_termination_ae(ae_table: pd.DataFrame) -> float:
    """Overall termination A/E: total recoveries over total expected recoveries.

    Expected recoveries in a cell are Exposed x AssumedRate (the assumed curve
    applied to the observed exposure), mirroring incidence's sum(Actual)/sum(Expected).
    Raises ``AnalysisError`` when there is no expectation at all.
    """
    if ae_table.empty:
        raise AnalysisError("Cannot compute overall termination A/E from an empty table")
    expected = float((ae_table["Exposed"] * ae_table["AssumedRate"]).sum())
    if expected <= 0:
        raise AnalysisError("Cannot compute overall termination A/E with zero expectation")
    return float(ae_table["Recovered"].sum() / expected)
