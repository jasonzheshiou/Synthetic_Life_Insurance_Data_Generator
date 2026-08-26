"""Lapse rate model: ported GLM lapse rates + vectorised annual simulation.

A *lapse* is a policyholder stopping premiums so a benefit line ends early.
Lapse is **benefit-level**, not policy-level: each of the four benefit lines
(Death / CI / TPD / IP) lapses independently at its own rate, because the GLM
applies a per-benefit multiplier (Death 0.70, CI 0.90, TPD 1.00, IP 1.30). A
policy can therefore drop IP early while keeping Death to term.

Re-architected per REMAINING-WORK §1: the original row-wise (``iterrows``)
simulation is replaced by a vectorised annual loop that threads the single RNG
stream of the pipeline (determinism contract). All numbers are ported verbatim
from the original ``pipeline/helpers/_lapse_rates.py``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from experience.domain.enums import BenefitType

#: Per-multiplier clamp (original MULT_MIN / MULT_MAX).
MULT_MIN = 0.5
MULT_MAX = 2.5
#: Final lapse rate clamp (original RATE_MIN / RATE_MAX).
RATE_MIN = 0.01
RATE_MAX = 0.50
#: No lapse possible during the first 30 days after max(issue, study_start).
COOLING_OFF_DAYS = 30
#: Maximum policy year simulated (original terms run to ~50 years).
MAX_SIMULATION_YEARS = 50

#: Locked mapping: our occupation classes -> original lapse buckets
#: (REMAINING-WORK §1.3): most stable -> least lapse.
OCCUPATION_LAPSE_BUCKETS: dict[str, str] = {
    "Professional": "1",
    "White Collar": "2-3",
    "Homemaker": "2-3",
    "Light Manual": "4-5",
    "Blue Collar": "4-5",
    "Heavy Manual": "6-7",
    "Hazardous": "6-7",
}

#: Age bucket upper edges (inclusive), in order.
_AGE_BUCKET_EDGES: tuple[tuple[int, str], ...] = (
    (25, "18-25"),
    (35, "26-35"),
    (45, "36-45"),
    (55, "46-55"),
    (65, "56-65"),
    (200, "66+"),
)


class LapseFloors(BaseModel):
    """Base lapse rates for durations beyond the 15-year table."""

    model_config = ConfigDict(frozen=True)

    stepped: float = Field(gt=0, le=0.5)
    level: float = Field(gt=0, le=0.5)


class LapseModel(BaseModel):
    """Frozen GLM lapse model: base rate tables + eight multiplier maps."""

    model_config = ConfigDict(frozen=True)

    base_rates_stepped: dict[int, float]
    base_rates_level: dict[int, float]
    floors: LapseFloors
    age_mult: dict[str, float]
    gender_mult: dict[str, float]
    occupation_mult: dict[str, float]
    smoker_mult: dict[str, float]
    channel_mult: dict[str, float]
    benefit_mult: dict[BenefitType, float]
    super_mult: dict[str, float]
    premium_mult: dict[str, float]


#: Default model seeded from the original lapse-rate tables (ported verbatim).
DEFAULT_LAPSE_MODEL = LapseModel(
    base_rates_stepped={
        0: 0.070,
        1: 0.140,
        2: 0.145,
        3: 0.145,
        4: 0.140,
        5: 0.120,
        6: 0.100,
        7: 0.085,
        8: 0.075,
        9: 0.065,
        10: 0.055,
        11: 0.048,
        12: 0.042,
        13: 0.037,
        14: 0.033,
        15: 0.030,
    },
    base_rates_level={
        0: 0.045,
        1: 0.100,
        2: 0.085,
        3: 0.075,
        4: 0.065,
        5: 0.055,
        6: 0.048,
        7: 0.042,
        8: 0.038,
        9: 0.034,
        10: 0.030,
        11: 0.027,
        12: 0.025,
        13: 0.023,
        14: 0.021,
        15: 0.020,
    },
    floors=LapseFloors(stepped=0.020, level=0.015),
    age_mult={
        "18-25": 1.15,
        "26-35": 1.00,
        "36-45": 0.90,
        "46-55": 0.85,
        "56-65": 0.95,
        "66+": 1.10,
    },
    gender_mult={"Male": 1.00, "Female": 0.90},
    occupation_mult={"1": 0.80, "2-3": 0.90, "4-5": 1.00, "6-7": 1.15},
    smoker_mult={"Non-Smoker": 1.00, "Ex-Smoker": 0.95, "Smoker": 1.10},
    channel_mult={
        "Super Default": 0.50,
        "Super Voluntary": 0.70,
        "Retail Advised": 1.00,
        "Direct": 1.10,
    },
    benefit_mult={
        BenefitType.DEATH: 0.70,
        BenefitType.CI: 0.90,
        BenefitType.TPD: 1.00,
        BenefitType.IP: 1.30,
    },
    super_mult={"Yes": 0.55, "No": 1.00},
    premium_mult={"Stepped": 1.00, "Level": 0.65},
)


def age_bucket_label(age: int) -> str:
    """Age-bucket label for a single age."""
    for edge, label in _AGE_BUCKET_EDGES:
        if age <= edge:
            return label
    return "66+"


def base_rate_for(model: LapseModel, premium_type: str, duration_years: int) -> float:
    """Base lapse rate for a policy duration year (floor beyond 15)."""
    table = model.base_rates_stepped if premium_type == "Stepped" else model.base_rates_level
    if duration_years <= 15:
        return float(table[duration_years])
    return float(model.floors.stepped if premium_type == "Stepped" else model.floors.level)


def _lookup_array(values: np.ndarray, table: dict[str, float], default: float = 1.0) -> np.ndarray:
    """Vectorised multiplier lookup with a neutral fallback for unknown keys."""
    out = np.full(len(values), default, dtype=np.float64)
    for key, mult in table.items():
        out[values == key] = mult
    return out


def _age_mult_array(ages: np.ndarray, model: LapseModel) -> np.ndarray:
    """Vectorised age-multiplier lookup."""
    labels = np.full(len(ages), "66+", dtype=object)
    for edge, label in _AGE_BUCKET_EDGES:
        labels = np.where(ages <= edge, label, labels)
    return _lookup_array(labels, model.age_mult)


def simulate_lapse(
    *,
    issue_dates: np.ndarray,
    expiry_dates: np.ndarray,
    dob: np.ndarray,
    genders: np.ndarray,
    occupation_classes: np.ndarray,
    smoker_statuses: np.ndarray,
    channels: np.ndarray,
    premium_types: np.ndarray,
    inside_super: np.ndarray,
    study_start: np.datetime64,
    study_end: np.datetime64,
    model: LapseModel,
    rng: np.random.Generator,
) -> dict[BenefitType, np.ndarray]:
    """Vectorised annual lapse simulation for all four benefit lines.

    Per policy-year and per benefit (fixed order Death -> CI -> TPD -> IP) the
    GLM rate is computed for the whole population and a uniform draw decides
    the lapse; the lapse day is uniform within the in-force year. A single RNG
    stream is threaded through all draws in a fixed order (determinism
    contract); draws for the whole population always happen, so the stream is
    independent of which policies happen to be active.

    Returns:
        Per-benefit datetime64[D] arrays; ``NaT`` where the benefit never
        lapsed before term end (or the study window).
    """
    n = len(issue_dates)
    nat = np.datetime64("NaT", "D")
    lapse_dates: dict[BenefitType, np.ndarray] = {
        b: np.full(n, nat, dtype="datetime64[D]") for b in BenefitType
    }
    if n == 0:
        return lapse_dates

    issue = issue_dates.astype("datetime64[D]")
    expiry = expiry_dates.astype("datetime64[D]")
    birth = dob.astype("datetime64[D]")
    start_64 = np.asarray(study_start).astype("datetime64[D]")
    end_64 = np.asarray(study_end).astype("datetime64[D]")

    # Lapse clock starts at max(issue, study_start); the cooling-off period
    # (no lapse possible) trims the first COOLING_OFF_DAYS of it.
    eff_start = np.maximum(issue, start_64)
    eff_end = np.minimum(expiry, end_64)
    cooling_end = eff_start + np.timedelta64(COOLING_OFF_DAYS, "D")

    in_window = eff_end > cooling_end
    active: dict[BenefitType, np.ndarray] = {b: in_window.copy() for b in BenefitType}

    # --- policy-level multipliers (shared across benefits and years) --------
    gender_m = _lookup_array(genders, model.gender_mult)
    buckets = np.array([OCCUPATION_LAPSE_BUCKETS.get(str(o), "4-5") for o in occupation_classes])
    occ_m = _lookup_array(buckets, model.occupation_mult)
    smoker_m = _lookup_array(smoker_statuses, model.smoker_mult)
    channel_m = _lookup_array(channels, model.channel_mult)
    super_m = np.where(inside_super, float(model.super_mult["Yes"]), float(model.super_mult["No"]))
    premium_m = _lookup_array(premium_types, model.premium_mult)
    policy_mult = np.clip(
        gender_m * occ_m * smoker_m * channel_m * super_m * premium_m, MULT_MIN, MULT_MAX
    )

    # --- maximum policy year to simulate ------------------------------------
    span_days = (eff_end - cooling_end).astype("timedelta64[D]").astype(np.int64)
    max_years = int(span_days[in_window].max() // 365) + 1 if in_window.any() else 0
    max_years = min(max_years, MAX_SIMULATION_YEARS)
    if max_years <= 0:
        return lapse_dates

    stepped_arr = np.array(
        [base_rate_for(model, "Stepped", y) for y in range(max_years)], dtype=np.float64
    )
    level_arr = np.array(
        [base_rate_for(model, "Level", y) for y in range(max_years)], dtype=np.float64
    )

    # --- vectorised annual loop ----------------------------------------------
    for k in range(1, max_years + 1):
        year_start = eff_start + np.timedelta64((k - 1) * 365, "D")
        year_end = np.minimum(eff_start + np.timedelta64(k * 365, "D"), eff_end)
        lo = np.maximum(year_start, cooling_end)
        in_force = year_end > lo
        if not in_force.any():
            continue

        span = (year_end - lo).astype("timedelta64[D]").astype(np.int64)
        ages = (lo - birth).astype("timedelta64[D]").astype(np.int64) // 365
        age_m = _age_mult_array(ages, model)
        base = np.where(premium_types == "Stepped", stepped_arr[k - 1], level_arr[k - 1])

        for benefit in BenefitType:
            eligible = active[benefit] & in_force
            rate = np.clip(
                base * age_m * policy_mult * float(model.benefit_mult[benefit]),
                RATE_MIN,
                RATE_MAX,
            )
            # Both draws always happen for the whole population so the stream
            # order is fixed independent of which policies are active/lapse.
            draw = rng.random(n)
            lapsed = eligible & (draw < rate)
            day_draw = rng.random(n)
            offsets = (day_draw * (span + 1)).astype(np.int64)
            if lapsed.any():
                lapse_dates[benefit][lapsed] = (lo + offsets.astype("timedelta64[D]"))[lapsed]
                active[benefit] &= ~lapsed

    return lapse_dates


def effective_expiry(exposure: pd.DataFrame, benefit: BenefitType) -> np.ndarray:
    """Benefit-level in-force end date: min(policy_expiry, <benefit>_lapse_date).

    A NaT lapse date means the benefit never lapsed before term end, so the
    policy expiry is returned unchanged. When the lapse column is absent (e.g.
    stores built before the lapse model) the policy expiry is returned.
    """
    expiry = pd.to_datetime(exposure["policy_expiry_date"]).to_numpy().astype("datetime64[D]")
    col = f"{benefit.value.lower()}_lapse_date"
    if col in exposure.columns:
        lapse = pd.to_datetime(exposure[col]).to_numpy().astype("datetime64[D]")
        expiry = np.where(np.isnat(lapse), expiry, np.minimum(expiry, lapse))
    return expiry
