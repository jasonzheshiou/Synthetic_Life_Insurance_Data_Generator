"""Non-rate constants shared across the domain and simulation layers.

Numeric rate tables (incidence age rates, gender/occupation factors, diagnosis
mix, recovery curves) live in the modular rate layers under ``experience.rates``
(Layer A: base actual rates; Layer B: actuarial assumptions). This module keeps
only the structural constants: study period, targets, claim-outcome
probabilities, vocabulary lists (decline/termination reasons, waiting periods),
and exposure-generation parameters.
"""

from datetime import date

from experience.domain.enums import BenefitType, ClaimOutcome

# ============================================================================
# Study period & defaults (original: STUDY_PERIOD_START/END, main() targets)
# ============================================================================

STUDY_PERIOD_START = date(2015, 1, 1)
STUDY_PERIOD_END = date(2024, 12, 31)
DEFAULT_SEED = 42
N_POLICIES_DEFAULT = 250_000

#: Default claim-count targets per benefit (original generator signatures).
DEFAULT_TARGETS: dict[BenefitType, int] = {
    BenefitType.DEATH: 5_000,
    BenefitType.CI: 12_000,
    BenefitType.TPD: 8_000,
    BenefitType.IP: 15_000,
}

#: Benchmark age grid (inclusive), original ``range(18, 71)``.
BENCHMARK_AGE_MIN = 18
BENCHMARK_AGE_MAX = 70

# ============================================================================
# Claim outcomes (probability per outcome), original CLAIM_OUTCOMES
# ============================================================================

CLAIM_OUTCOMES: dict[BenefitType, dict[ClaimOutcome, float]] = {
    BenefitType.DEATH: {
        ClaimOutcome.ACCEPTED: 0.96,
        ClaimOutcome.DECLINED: 0.02,
        ClaimOutcome.PENDING: 0.02,
    },
    BenefitType.CI: {
        ClaimOutcome.ACCEPTED: 0.88,
        ClaimOutcome.DECLINED: 0.07,
        ClaimOutcome.WITHDRAWN: 0.03,
        ClaimOutcome.PENDING: 0.02,
    },
    BenefitType.TPD: {
        ClaimOutcome.ACCEPTED: 0.82,
        ClaimOutcome.DECLINED: 0.10,
        ClaimOutcome.WITHDRAWN: 0.05,
        ClaimOutcome.PENDING: 0.03,
    },
    BenefitType.IP: {
        ClaimOutcome.ACCEPTED: 0.90,
        ClaimOutcome.DECLINED: 0.05,
        ClaimOutcome.WITHDRAWN: 0.03,
        ClaimOutcome.PENDING: 0.02,
    },
}

DECLINE_REASONS_TPD_IP = [
    "Not Permanently Disabled",
    "Not Totally Disabled",
    "Pre-existing Condition",
    "Non-disclosure",
    "Policy Lapsed",
    "Exclusion Applied",
    "Waiting Period Not Met",
    "Insufficient Medical Evidence",
    "Not Under Definition",
    "Fraud",
]

DECLINE_REASONS_DEATH_CI = [
    "Pre-existing Condition",
    "Non-disclosure",
    "Policy Lapsed",
    "Exclusion Applied",
    "Waiting Period Not Met",
    "Insufficient Medical Evidence",
    "Not Under Definition",
    "Fraud",
    "Suicide Exclusion",
]

TERMINATION_REASONS_IP = [
    "Recovery/Return to Work",
    "Death",
    "Reached Maximum Benefit",
    "Policy Lapsed",
    "Retirement",
    "Transferred to TPD",
    "Other",
]

# ============================================================================
# Exposure generation parameters (original generate_unified_exposure)
# ============================================================================

#: Policies may be issued from this epoch up to study end.
ISSUE_EPOCH = date(2010, 1, 1)

GENDER_WEIGHTS: dict[str, float] = {"Male": 0.55, "Female": 0.45}
SMOKER_WEIGHTS: dict[str, float] = {"Non-Smoker": 0.75, "Smoker": 0.15, "Ex-Smoker": 0.10}
STATE_WEIGHTS: dict[str, float] = {
    "NSW": 0.32,
    "VIC": 0.26,
    "QLD": 0.20,
    "WA": 0.10,
    "SA": 0.07,
    "TAS": 0.02,
    "ACT": 0.02,
    "NT": 0.01,
}
CHANNEL_WEIGHTS: dict[str, float] = {
    "Super Default": 0.45,
    "Super Voluntary": 0.20,
    "Retail Advised": 0.25,
    "Direct": 0.10,
}

#: Probability a policy carries each benefit line.
BENEFIT_ATTACHMENT: dict[BenefitType, float] = {
    BenefitType.DEATH: 0.85,
    BenefitType.CI: 0.65,
    BenefitType.TPD: 0.75,
    BenefitType.IP: 0.60,
}

#: Probability a policy carries stepped premiums (original generation).
#: Level premiums otherwise; inside_super is derived from the Super* channels.
PREMIUM_TYPE_STEPPED_PROB = 0.60

#: Probability a policy sits inside a superannuation fund (lapse GLM input).
INSIDE_SUPER_PROB = 0.35

#: Sum-insured lognormal parameters (mean, sigma) and clip bounds per benefit.
#: White-collar classes ("Professional", "White Collar") use the higher set.
SUM_INSURED_PARAMS: dict[BenefitType, tuple[tuple[float, float], int, int]] = {
    BenefitType.DEATH: ((13.0, 0.5), 100_000, 2_000_000),
    BenefitType.CI: ((12.5, 0.5), 50_000, 1_000_000),
    BenefitType.TPD: ((12.7, 0.5), 100_000, 1_500_000),
}
SUM_INSURED_PARAMS_WHITE_COLLAR: dict[BenefitType, tuple[tuple[float, float], int, int]] = {
    BenefitType.DEATH: ((13.5, 0.7), 100_000, 5_000_000),
    BenefitType.CI: ((13.0, 0.6), 50_000, 2_000_000),
    BenefitType.TPD: ((13.0, 0.6), 100_000, 3_000_000),
}

#: IP monthly benefit = int(monthly_income * factor); income ~ lognormal clipped.
IP_INCOME_LOGNORMAL: tuple[float, float] = (10.5, 0.4)
IP_INCOME_BOUNDS: tuple[int, int] = (3_000, 25_000)
IP_BENEFIT_FACTOR = 0.75

#: Policy term selection weights (original choice probabilities).
TPD_WAITING_WEIGHTS = [0.20, 0.55, 0.25]
TPD_BENEFIT_PERIOD_WEIGHTS = [0.25, 0.40, 0.20, 0.10, 0.05]
TPD_DEFINITION_WEIGHTS = [0.60, 0.15, 0.25]
IP_WAITING_WEIGHTS = [0.15, 0.35, 0.30, 0.15, 0.05]
IP_BENEFIT_PERIOD_WEIGHTS = [0.20, 0.35, 0.25, 0.10, 0.05, 0.05]

#: Maximum claim duration in months (schema cap) — 30 years.
MAX_CLAIM_DURATION_MONTHS = 360


# ============================================================================
# Policy-term vocabularies (original constants)
# ============================================================================

WAITING_PERIODS_TPD = ["3 months", "6 months", "12 months"]
BENEFIT_PERIODS_TPD = ["To Age 60", "To Age 65", "To Age 70", "2 Years", "5 Years"]
TPD_DEFINITIONS = ["Any Occupation", "Own Occupation", "Activities of Daily Living"]

WAITING_PERIODS_IP = ["14 days", "30 days", "90 days", "6 months", "12 months"]
BENEFIT_PERIODS_IP = ["To Age 60", "To Age 65", "To Age 70", "2 Years", "5 Years", "Lifetime"]

DISTRIBUTION_CHANNELS = ["Super Default", "Super Voluntary", "Retail Advised", "Direct"]
STATES = ["NSW", "VIC", "QLD", "WA", "SA", "TAS", "ACT", "NT"]
SMOKER_STATUSES = ["Non-Smoker", "Smoker", "Ex-Smoker"]
