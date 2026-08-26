"""Raw rate tables ported verbatim from the original project.

This is the single source of truth for the *default* values of both rate layers:

- Layer A (base actual rates) — ``DEFAULT_BASE_RATES`` in ``base_rates.py``
- Layer B (actuarial assumptions) — ``DEFAULT_ACTUARIAL_ASSUMPTIONS`` in
  ``actuarial.py``, which by default equals the base rates so that baseline
  A/E ~= 1.0 by construction.

Users tweak either layer independently via YAML/JSON files or Python; nothing
here is imported directly by simulation or analysis code (they consume the
typed models instead).
"""

from __future__ import annotations

from experience.domain.enums import BenefitType, DiagnosisCategory

# ============================================================================
# Incidence age-rate tables (per 1,000 exposed person-years)
# ============================================================================

DEATH_AGE_RATES_PER_1000: dict[int, float] = {
    18: 0.15,
    25: 0.21,
    30: 0.27,
    35: 0.36,
    40: 0.52,
    45: 0.76,
    50: 1.13,
    55: 1.74,
    60: 2.71,
    65: 4.20,
    70: 6.47,
    75: 9.95,
    80: 15.29,
}

CI_AGE_RATES_PER_1000: dict[int, float] = {
    18: 0.3,
    25: 0.7,
    30: 1.3,
    35: 2.3,
    40: 4.2,
    45: 7.4,
    50: 12.0,
    55: 17.9,
    60: 24.3,
    65: 28.5,
    70: 28.0,
}

TPD_AGE_RATES_PER_1000: dict[int, float] = {
    18: 2.5,
    25: 3.4,
    30: 4.6,
    35: 6.0,
    40: 7.8,
    45: 9.8,
    50: 12.4,
    55: 15.6,
    60: 19.2,
    65: 23.0,
    70: 27.0,
}

IP_AGE_RATES_PER_1000: dict[int, float] = {
    18: 8.0,
    25: 12.0,
    30: 15.0,
    35: 18.0,
    40: 22.0,
    45: 28.0,
    50: 35.0,
    55: 42.0,
    60: 48.0,
    65: 45.0,
    70: 38.0,
}

#: Fallback rate for ages missing from a table (Death interpolates instead).
BASE_RATE_DEFAULTS: dict[BenefitType, float] = {
    BenefitType.CI: 5.0,
    BenefitType.TPD: 3.0,
    BenefitType.IP: 15.0,
}

#: Female / male rate factor per benefit (original gender_factor).
GENDER_FACTORS: dict[BenefitType, float] = {
    BenefitType.DEATH: 0.77,
    BenefitType.CI: 0.90,
    BenefitType.TPD: 0.85,
    BenefitType.IP: 0.95,
}

# ============================================================================
# Occupation classes: population selection weights + per-benefit multipliers
# ============================================================================

OCCUPATION_CLASSES_RAW: dict[str, dict[str, float]] = {
    "Professional": {
        "weight": 0.15,
        "death_mult": 0.6,
        "ci_mult": 0.7,
        "tpd_mult": 0.7,
        "ip_mult": 1.2,
    },
    "White Collar": {
        "weight": 0.30,
        "death_mult": 1.0,
        "ci_mult": 1.0,
        "tpd_mult": 1.0,
        "ip_mult": 1.0,
    },
    "Light Manual": {
        "weight": 0.20,
        "death_mult": 1.3,
        "ci_mult": 1.2,
        "tpd_mult": 1.4,
        "ip_mult": 1.1,
    },
    "Blue Collar": {
        "weight": 0.15,
        "death_mult": 1.6,
        "ci_mult": 1.4,
        "tpd_mult": 2.0,
        "ip_mult": 1.2,
    },
    "Heavy Manual": {
        "weight": 0.08,
        "death_mult": 2.2,
        "ci_mult": 1.8,
        "tpd_mult": 3.0,
        "ip_mult": 1.4,
    },
    "Hazardous": {
        "weight": 0.02,
        "death_mult": 3.5,
        "ci_mult": 2.5,
        "tpd_mult": 4.5,
        "ip_mult": 1.6,
    },
    "Homemaker": {
        "weight": 0.10,
        "death_mult": 0.9,
        "ci_mult": 0.85,
        "tpd_mult": 1.2,
        "ip_mult": 0.5,
    },
}

# ============================================================================
# Diagnosis mix (weights / avg age / trend) and specific diagnoses
# ============================================================================

TPD_DIAGNOSIS_MIX_RAW: dict[DiagnosisCategory, dict[str, float | str]] = {
    DiagnosisCategory.MUSCULOSKELETAL: {"weight": 0.28, "avg_age": 48, "trend": "increasing"},
    DiagnosisCategory.MENTAL_HEALTH: {"weight": 0.22, "avg_age": 38, "trend": "increasing"},
    DiagnosisCategory.CANCER: {"weight": 0.20, "avg_age": 52, "trend": "flat"},
    DiagnosisCategory.CARDIOVASCULAR: {"weight": 0.12, "avg_age": 55, "trend": "decreasing"},
    DiagnosisCategory.NEUROLOGICAL: {"weight": 0.06, "avg_age": 50, "trend": "flat"},
    DiagnosisCategory.INJURY_ACCIDENT: {"weight": 0.07, "avg_age": 40, "trend": "flat"},
    DiagnosisCategory.OTHER: {"weight": 0.05, "avg_age": 45, "trend": "flat"},
}

#: CI diagnosis mix — ported from the original ``CI_DIAGNOSIS_CATEGORIES``
#: (generate_death_ci_data.py): Cancer 0.48 / Cardiovascular 0.22 /
#: Neurological 0.08 / Organ Failure 0.06 / Major Trauma 0.07 /
#: Other Serious Conditions 0.09. The original six categories map onto the
#: shared ``DiagnosisCategory`` vocabulary (Organ Failure + Other Serious
#: Conditions -> ``OTHER``, Major Trauma -> ``INJURY_ACCIDENT``), so CI claims
#: get their own mix while TPD/IP keep theirs.
CI_DIAGNOSIS_MIX_RAW: dict[DiagnosisCategory, dict[str, float | str]] = {
    DiagnosisCategory.CANCER: {"weight": 0.48, "avg_age": 52, "trend": "flat"},
    DiagnosisCategory.CARDIOVASCULAR: {"weight": 0.22, "avg_age": 55, "trend": "decreasing"},
    DiagnosisCategory.NEUROLOGICAL: {"weight": 0.08, "avg_age": 50, "trend": "flat"},
    DiagnosisCategory.INJURY_ACCIDENT: {"weight": 0.07, "avg_age": 40, "trend": "flat"},
    DiagnosisCategory.OTHER: {"weight": 0.15, "avg_age": 50, "trend": "flat"},
}

IP_DIAGNOSIS_MIX_RAW: dict[DiagnosisCategory, dict[str, float | str]] = {
    DiagnosisCategory.MENTAL_HEALTH: {"weight": 0.35, "avg_age": 38, "trend": "increasing"},
    DiagnosisCategory.MUSCULOSKELETAL: {"weight": 0.25, "avg_age": 45, "trend": "increasing"},
    DiagnosisCategory.CANCER: {"weight": 0.12, "avg_age": 52, "trend": "flat"},
    DiagnosisCategory.CARDIOVASCULAR: {"weight": 0.08, "avg_age": 55, "trend": "decreasing"},
    DiagnosisCategory.INJURY_ACCIDENT: {"weight": 0.10, "avg_age": 40, "trend": "flat"},
    DiagnosisCategory.OTHER: {"weight": 0.10, "avg_age": 42, "trend": "flat"},
}

SPECIFIC_DIAGNOSES_RAW: dict[DiagnosisCategory, list[str]] = {
    DiagnosisCategory.MUSCULOSKELETAL: [
        "Back Disorder",
        "Neck Disorder",
        "Joint Disorder",
        "Arthritis",
        "Spinal Disorder",
    ],
    DiagnosisCategory.MENTAL_HEALTH: [
        "Depression",
        "Anxiety",
        "Stress-Related",
        "Adjustment Disorder",
        "PTSD",
    ],
    DiagnosisCategory.CANCER: [
        "Breast Cancer",
        "Lung Cancer",
        "Colorectal Cancer",
        "Prostate Cancer",
        "Melanoma",
        "Other Cancer",
    ],
    DiagnosisCategory.CARDIOVASCULAR: [
        "Heart Disease",
        "Stroke",
        "Hypertension",
        "Cardiomyopathy",
        "Valvular Disease",
    ],
    DiagnosisCategory.NEUROLOGICAL: [
        "Multiple Sclerosis",
        "Parkinson's Disease",
        "Epilepsy",
        "Motor Neurone Disease",
        "Neuropathy",
    ],
    DiagnosisCategory.INJURY_ACCIDENT: [
        "Fracture",
        "Soft Tissue Injury",
        "Head Injury",
        "Burn",
        "Amputation",
    ],
    DiagnosisCategory.OTHER: [
        "Respiratory",
        "Gastrointestinal",
        "Infectious Disease",
        "Endocrine",
        "Other",
    ],
}

# ============================================================================
# Monthly recovery/termination rate curves (probability per open claim-month)
# 30-year (360-month) curves with a smooth declining shape:
#   Year 1:  ~10% monthly, highest in early months, decreasing
#   Year 2:  ~5% monthly
#   Year 3-5: declining from ~1% toward ~0.5%
#   Year 5+: flat at ~0.5% (long-tail plateau)
# ============================================================================


def _recovery_curve_360(
    y1_hi: float,
    y1_lo: float,
    y2_hi: float,
    y2_lo: float,
    y35_hi: float,
    y35_lo: float,
    y5_flat: float,
) -> list[float]:
    """Generate a 360-month (30-year) recovery curve with linear phases.

    Parameters
    ----------
    y1_hi, y1_lo: Year 1 (months 0-11) start and end rates.
    y2_hi, y2_lo: Year 2 (months 12-23) start and end rates.
    y35_hi, y35_lo: Years 3-5 (months 24-59) start and end rates.
    y5_flat: Year 5+ (months 60-359) constant rate.

    Returns
    -------
    list[float]: 360 monthly rates, monotonically non-increasing.
    """
    year1 = [y1_hi + (y1_lo - y1_hi) * m / 11 for m in range(12)]
    year2 = [y2_hi + (y2_lo - y2_hi) * m / 11 for m in range(12)]
    years35 = [y35_hi + (y35_lo - y35_hi) * m / 35 for m in range(36)]
    year5_plus = [y5_flat] * 300
    return year1 + year2 + years35 + year5_plus


IP_RECOVERY_CURVES_RAW: dict[DiagnosisCategory, list[float]] = {
    DiagnosisCategory.INJURY_ACCIDENT: _recovery_curve_360(
        0.22, 0.13, 0.10, 0.06, 0.019, 0.009, 0.008
    ),
    DiagnosisCategory.MUSCULOSKELETAL: _recovery_curve_360(
        0.18, 0.11, 0.08, 0.05, 0.016, 0.008, 0.007
    ),
    DiagnosisCategory.MENTAL_HEALTH: _recovery_curve_360(
        0.14, 0.08, 0.06, 0.04, 0.013, 0.007, 0.006
    ),
    DiagnosisCategory.OTHER: _recovery_curve_360(
        0.11, 0.07, 0.05, 0.035, 0.011, 0.006, 0.005
    ),
    DiagnosisCategory.CARDIOVASCULAR: _recovery_curve_360(
        0.095, 0.06, 0.045, 0.03, 0.009, 0.005, 0.004
    ),
    DiagnosisCategory.CANCER: _recovery_curve_360(
        0.075, 0.05, 0.035, 0.025, 0.007, 0.004, 0.003
    ),
}
