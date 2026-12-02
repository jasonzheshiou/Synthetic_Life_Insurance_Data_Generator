#!/usr/bin/env python3
"""Dump React-port fixtures out of the Python engine (single source of truth).

Writes:

* ``react_port/sample/bundle.json``  — embedded in the single-file build: default
  assumptions + every preset + one real generated dataset (frames + A/E) so a
  fresh browser opens with real figures.
* ``react_port/parity/analysis/*.csv`` — A/E, termination and benchmark frames for a
  *fixed* input dataset, so the JS analysis can be checked digit-for-digit.
* ``react_port/parity/stats/*.json``   — generator fingerprints (counts, mixes,
  A/E by year, lapse rates) per scenario, so the JS generator can be checked
  statistically (JS uses its own RNG stream, so counts match only in distribution).

Run with the project venv: ``.venv/bin/python scripts/export_react_fixtures.py``.
"""

from __future__ import annotations

import gzip
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from experience import (  # noqa: E402
    Assumptions,
    BenefitType,
    list_presets,
    load_preset,
    run_pipeline,
)
from experience.domain import constants as C  # noqa: E402
from experience.rates import lapse as L  # noqa: E402

SAMPLE = ROOT / "react_port" / "sample"
PARITY = ROOT / "react_port" / "parity"

#: Preset blurbs shown on the Presets page (mirrored from the Streamlit UI).
PRESET_NOTES = {
    "baseline": "Defaults: seed 42, no controls, lapse enabled.",
    "covid": "Death shock x1.15 over 2020-2022.",
    "mental_health_stress": "IP drift +0.05/yr since 2019; Mental Health recovery x1.5.",
    "custom": "Commented template: every field at its default.",
    "standard_mortality": "Layer B only: Death table ~10% lighter, calibration off (A/E != 1).",
}


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (date,)):
        return obj.isoformat()
    if isinstance(obj, BenefitType):
        return obj.value
    if hasattr(obj, "value"):
        return obj.value
    if isinstance(obj, pd.Timestamp):
        return obj.date().isoformat()
    raise TypeError(f"not JSON serialisable: {type(obj)}")


def _frame(frame: pd.DataFrame) -> dict[str, Any]:
    """Columnar JSON for a frame (keeps dtype intent, compresses well)."""
    out: dict[str, Any] = {}
    for column in frame.columns:
        series = frame[column]
        if str(series.dtype).startswith("datetime") or str(series.dtype) == "date":
            out[str(column)] = [None if pd.isna(v) else pd.Timestamp(v).date().isoformat() for v in series]
        elif series.dtype == "bool":
            out[str(column)] = [bool(v) for v in series]
        elif pd.api.types.is_integer_dtype(series):
            out[str(column)] = [None if pd.isna(v) else int(v) for v in series]
        elif pd.api.types.is_float_dtype(series):
            out[str(column)] = [None if pd.isna(v) else float(v) for v in series]
        else:
            out[str(column)] = [None if pd.isna(v) else str(v) for v in series]
    return {"columns": [str(c) for c in frame.columns], "data": out}


def _assumptions(assumptions: Assumptions) -> dict[str, Any]:
    return json.loads(assumptions.model_dump_json())


def _benefit_keyed(mapping: dict[Any, Any]) -> dict[str, Any]:
    return {str(key.value if hasattr(key, "value") else key): value for key, value in mapping.items()}


def run_stats(result: Any) -> dict[str, Any]:
    """Statistical fingerprint of one generated dataset (for generator parity)."""
    exposure = result.store.exposure
    stats: dict[str, Any] = {
        "n_policies": int(len(exposure)),
        "benefits": {},
        "exposure_mix": {},
        "lapse": {},
        "issue_year": {},
        "expiry_year": {},
        "sums": {},
    }
    for column in ("gender", "smoker_status", "occupation_class", "distribution_channel", "state", "premium_type"):
        stats["exposure_mix"][column] = {
            str(k): int(v) for k, v in exposure[column].value_counts().sort_index().items()
        }
    for column, label in (("policy_issue_date", "issue_year"), ("policy_expiry_date", "expiry_year")):
        years = pd.to_datetime(exposure[column]).dt.year.value_counts().sort_index()
        stats[label] = {str(int(k)): int(v) for k, v in years.items()}
    for column in ("death_sum_insured", "ci_sum_insured", "tpd_sum_insured", "ip_monthly_benefit"):
        stats["sums"][column] = {
            "mean": round(float(exposure[column].mean()), 4),
            "p50": round(float(exposure[column].median()), 4),
            "min": round(float(exposure[column].min()), 4),
            "max": round(float(exposure[column].max()), 4),
        }
    for benefit in BenefitType:
        key = benefit.value.lower()
        held = int(exposure[f"has_{key}"].sum())
        lapsed = int(exposure[f"{key}_lapse_date"].notna().sum())
        claims = result.store.claims(benefit)
        ae = result.ae[benefit]
        by_year = (
            ae.groupby("Year", as_index=False)[["Actual", "Expected"]]
            .sum()
            .assign(AE=lambda d: d["Actual"] / d["Expected"])
            if len(ae)
            else pd.DataFrame(columns=["Year", "Actual", "Expected", "AE"])
        )
        entry: dict[str, Any] = {
            "claims": int(len(claims)),
            "held": held,
            "lapsed": lapsed,
            "lapse_rate": round(lapsed / held, 5) if held else 0.0,
            "overall_ae": round(float(ae["Actual"].sum() / ae["Expected"].sum()), 5) if len(ae) else None,
            "ae_by_year": {
                str(int(row.Year)): round(float(row.AE), 5) for row in by_year.itertuples()
            },
            "outcomes": {},
            "attained_age": {},
        }
        if not claims.empty:
            if "claim_outcome" in claims.columns:
                entry["outcomes"] = {str(k): int(v) for k, v in claims["claim_outcome"].value_counts().items()}
            age = claims["attained_age_at_onset"]
            entry["attained_age"] = {
                "mean": round(float(age.mean()), 4),
                "min": int(age.min()),
                "max": int(age.max()),
            }
            onset = pd.to_datetime(claims["claim_onset_date"])
            entry["onset_year"] = {str(int(k)): int(v) for k, v in onset.dt.year.value_counts().sort_index().items()}
            if "primary_diagnosis_category" in claims.columns:
                entry["diagnosis"] = {
                    str(k): int(v) for k, v in claims["primary_diagnosis_category"].value_counts().items()
                }
            if "decline_reason" in claims.columns:
                entry["decline_reasons"] = {
                    str(k): int(v) for k, v in claims["decline_reason"].value_counts().items()
                }
            if benefit is BenefitType.IP:
                entry["recovered"] = int(claims["is_recovered"].sum()) if "is_recovered" in claims else None
                if "claim_duration_months" in claims:
                    entry["claim_duration_months"] = {
                        "mean": round(float(claims["claim_duration_months"].mean()), 4),
                        "max": int(claims["claim_duration_months"].max()),
                    }
                if "ip_waiting_period" in claims:
                    entry["waiting_period"] = {
                        str(k): int(v) for k, v in claims["ip_waiting_period"].value_counts().items()
                    }
                    entry["benefit_period"] = {
                        str(k): int(v) for k, v in claims["ip_benefit_period"].value_counts().items()
                    }
            if benefit is BenefitType.TPD and "tpd_waiting_period" in claims:
                entry["waiting_period"] = {
                    str(k): int(v) for k, v in claims["tpd_waiting_period"].value_counts().items()
                }
                entry["benefit_period"] = {
                    str(k): int(v) for k, v in claims["tpd_benefit_period"].value_counts().items()
                }
                entry["definition"] = {
                    str(k): int(v) for k, v in claims["tpd_definition"].value_counts().items()
                }
        term = result.termination_ae.get(benefit)
        if term is not None and not term.empty:
            entry["termination_rows"] = int(len(term))
            entry["termination_overall_ae"] = round(float(term["Recovered"].sum() / (term["Exposed"] * term["AssumedRate"]).sum()), 5)
            entry["termination_by_diagnosis"] = {
                str(row.Diagnosis): [int(row.Exposed), int(row.Recovered)]
                for row in term.groupby("Diagnosis", as_index=False)[["Exposed", "Recovered"]]
                .sum()
                .itertuples()
            }
        entry["ae_rows"] = int(len(ae))
        entry["benchmark_rows"] = int(len(result.store.benchmarks.get(benefit, pd.DataFrame())))
        stats["benefits"][benefit.value] = entry
    return stats


def dump_constants() -> dict[str, Any]:
    """Structural constants the JS engine needs (rates come from the presets)."""
    return {
        "issueEpoch": C.ISSUE_EPOCH.isoformat(),
        "benchmarkAgeMin": C.BENCHMARK_AGE_MIN,
        "benchmarkAgeMax": C.BENCHMARK_AGE_MAX,
        "maxClaimDurationMonths": C.MAX_CLAIM_DURATION_MONTHS,
        "premiumTypeSteppedProb": C.PREMIUM_TYPE_STEPPED_PROB,
        "insideSuperProb": C.INSIDE_SUPER_PROB,
        "ipBenefitFactor": C.IP_BENEFIT_FACTOR,
        "ipIncomeLognormal": list(C.IP_INCOME_LOGNORMAL),
        "ipIncomeBounds": list(C.IP_INCOME_BOUNDS),
        "genderWeights": dict(C.GENDER_WEIGHTS),
        "smokerWeights": dict(C.SMOKER_WEIGHTS),
        "smokerStatuses": list(C.SMOKER_STATUSES),
        "stateWeights": dict(C.STATE_WEIGHTS),
        "states": list(C.STATES),
        "channelWeights": dict(C.CHANNEL_WEIGHTS),
        "distributionChannels": list(C.DISTRIBUTION_CHANNELS),
        "benefitAttachment": {b.value: p for b, p in C.BENEFIT_ATTACHMENT.items()},
        "sumInsuredParams": {
            b.value: {"mu": v[0][0], "sigma": v[0][1], "lo": v[1], "hi": v[2]}
            for b, v in C.SUM_INSURED_PARAMS.items()
        },
        "sumInsuredParamsWhiteCollar": {
            b.value: {"mu": v[0][0], "sigma": v[0][1], "lo": v[1], "hi": v[2]}
            for b, v in C.SUM_INSURED_PARAMS_WHITE_COLLAR.items()
        },
        "claimOutcomes": {
            b.value: {o.value: p for o, p in C.CLAIM_OUTCOMES[b].items()} for b in BenefitType
        },
        "declineReasonsDeathCi": list(C.DECLINE_REASONS_DEATH_CI),
        "declineReasonsTpdIp": list(C.DECLINE_REASONS_TPD_IP),
        "terminationReasonsIp": list(C.TERMINATION_REASONS_IP),
        "waitingPeriodsTpd": list(C.WAITING_PERIODS_TPD),
        "benefitPeriodsTpd": list(C.BENEFIT_PERIODS_TPD),
        "tpdDefinitions": list(C.TPD_DEFINITIONS),
        "waitingPeriodsIp": list(C.WAITING_PERIODS_IP),
        "benefitPeriodsIp": list(C.BENEFIT_PERIODS_IP),
        "lapse": {
            "coolingOffDays": L.COOLING_OFF_DAYS,
            "policyYearDays": 365,  # lapse.py uses literal 365-day policy years
            "daysPerYear": 365.25,
            "maxSimulationYears": L.MAX_SIMULATION_YEARS,
            "multMin": L.MULT_MIN,
            "multMax": L.MULT_MAX,
            "rateMin": L.RATE_MIN,
            "rateMax": L.RATE_MAX,
            "occupationBuckets": dict(L.OCCUPATION_LAPSE_BUCKETS),
            "ageBucketEdges": [[edge, label] for edge, label in L._AGE_BUCKET_EDGES],
        },
        "benefitKeyByEnum": {b.value: b.value.lower() for b in BenefitType},
    }


def write_full_store(sample_dir: Path, n_policies: int = 250_000) -> Path:
    """Write `store-250k.json.gz` — the full book the page fetches on demand.

    The single HTML file stays small by embedding only the 20k sample; the full
    250,000-policy run is published next to it, gzipped, in exactly the shape
    `react_port/src/core/storeIO.storeFromJson` reads, so *Data loading* can
    adopt it without changing the file the page boots from.
    """
    assumptions = Assumptions(n_policies=n_policies)
    result = run_pipeline(assumptions)
    store = result.store
    store_doc = {
        "kind": "lie-store",
        "version": 1,
        "generatedIn": "python (scripts/export_react_fixtures.py)",
        "assumptions": _assumptions(assumptions),
        "summary": result.summary,
        "exposure": _frame(store.exposure),
        "claims": _benefit_keyed({b: _frame(store.claims(b)) for b in BenefitType}),
        "benchmarks": _benefit_keyed({b: _frame(store.benchmarks[b]) for b in BenefitType}),
        "ae": _benefit_keyed({b: _frame(result.ae[b]) for b in BenefitType}),
        "terminationAe": _benefit_keyed(
            {b: _frame(t) for b, t in result.termination_ae.items() if t is not None and not t.empty}
        ),
    }
    raw = json.dumps(store_doc, default=_json_default, separators=(",", ":")).encode()
    gz = gzip.compress(raw, 9)
    out = Path(sample_dir) / "store-250k.json.gz"
    out.write_bytes(gz)
    print(
        f"sample/store-250k.json.gz: {len(raw) / 1024 / 1024:.1f} MB raw -> "
        f"{len(gz) / 1024 / 1024:.2f} MB gzipped ({len(store.exposure):,} policies)"
    )
    return out


def main() -> None:
    SAMPLE.mkdir(parents=True, exist_ok=True)
    (PARITY / "analysis").mkdir(parents=True, exist_ok=True)
    (PARITY / "stats").mkdir(parents=True, exist_ok=True)
    (PARITY / "input").mkdir(parents=True, exist_ok=True)

    # ---- 1. defaults + presets ------------------------------------------------
    presets = {name: _assumptions(load_preset(name)) for name in list_presets()}
    bundle: dict[str, Any] = {
        "defaults": _assumptions(Assumptions()),
        "presets": presets,
        "presetNotes": PRESET_NOTES,
        "presetOrder": list_presets(),
        "enums": {
            "benefits": [b.value for b in BenefitType],
        },
        "constants": dump_constants(),
    }

    # ---- 2. one real generated dataset (embedded sample) ---------------------
    quick = Assumptions(n_policies=20_000)
    result = run_pipeline(quick)
    store = result.store
    bundle["run"] = {
        "assumptions": _assumptions(quick),
        "summary": result.summary,
        "exposure": _frame(store.exposure),
        "claims": _benefit_keyed({b: _frame(store.claims(b)) for b in BenefitType}),
        "benchmarks": _benefit_keyed({b: _frame(store.benchmarks[b]) for b in BenefitType}),
        "ae": _benefit_keyed({b: _frame(result.ae[b]) for b in BenefitType}),
        "terminationAe": _benefit_keyed(
            {b: _frame(t) for b, t in result.termination_ae.items() if t is not None and not t.empty}
        ),
    }

    with (SAMPLE / "bundle.json").open("w", encoding="utf-8") as handle:
        json.dump(bundle, handle, default=_json_default, separators=(",", ":"))
    size = (SAMPLE / "bundle.json").stat().st_size
    print(f"sample/bundle.json: {size / 1024 / 1024:.2f} MB raw")

    write_full_store(SAMPLE)

    # ---- 3. parity fixtures --------------------------------------------------
    # Fixed input frames -> JS analysis must reproduce Python's A/E digit-for-digit.
    for name, frame in (
        ("exposure", store.exposure),
        ("death_claims", store.claims(BenefitType.DEATH)),
        ("ci_claims", store.claims(BenefitType.CI)),
        ("tpd_claims", store.claims(BenefitType.TPD)),
        ("ip_claims", store.claims(BenefitType.IP)),
    ):
        frame.to_csv(PARITY / "input" / f"{name}.csv", index=False)
    with (PARITY / "input" / "assumptions.json").open("w", encoding="utf-8") as handle:
        json.dump(_assumptions(quick), handle, default=_json_default)

    for benefit in BenefitType:
        result.ae[benefit].to_csv(PARITY / "analysis" / f"ae_{benefit.value}.csv", index=False)
        store.benchmarks[benefit].to_csv(PARITY / "analysis" / f"benchmark_{benefit.value}.csv", index=False)
        term = result.termination_ae.get(benefit)
        if term is not None and not term.empty:
            term.to_csv(PARITY / "analysis" / f"termination_{benefit.value}.csv", index=False)
    with (PARITY / "analysis" / "summary.json").open("w", encoding="utf-8") as handle:
        json.dump(result.summary, handle, default=_json_default, indent=2)

    # ---- 4. generator parity scenarios ---------------------------------------
    scenarios: dict[str, Assumptions] = {
        "baseline_20k": Assumptions(n_policies=20_000),
        "covid": load_preset("covid"),
        "mental_health_stress": load_preset("mental_health_stress"),
        "standard_mortality": load_preset("standard_mortality"),
        "no_lapse": Assumptions(n_policies=20_000, lapse=None),
        "auto_calibrate": Assumptions(n_policies=20_000, expected_basis="auto_calibrate"),
        "seed_7": Assumptions(n_policies=20_000, seed=7),
        "drift_ip": Assumptions(
            n_policies=20_000,
            drift=[
                {
                    "start_date": date(2018, 1, 1),
                    "end_date": date(2024, 12, 31),
                    "benefit": BenefitType.IP,
                    "slope_per_year": 0.05,
                }
            ],
        ),
        "shock_death": Assumptions(
            n_policies=20_000,
            shocks=[
                {
                    "name": "test shock",
                    "start_date": date(2020, 1, 1),
                    "end_date": date(2021, 12, 31),
                    "factors": {BenefitType.DEATH: 1.4},
                }
            ],
        ),
        "volatility": Assumptions(
            n_policies=20_000,
            volatility=[
                {
                    "start_date": date(2015, 1, 1),
                    "end_date": date(2024, 12, 31),
                    "sigma": 0.25,
                }
            ],
        ),
    }
    for name, assumptions in scenarios.items():
        scenario_result = run_pipeline(assumptions)
        stats = run_stats(scenario_result)
        stats["assumptions"] = _assumptions(assumptions)
        with (PARITY / "stats" / f"{name}.json").open("w", encoding="utf-8") as handle:
            json.dump(stats, handle, default=_json_default, indent=1)
        print(f"stats/{name}.json: {stats['benefits']['Death']['claims']} death claims")

    index = {
        "generated": pd.Timestamp.utcnow().isoformat(),
        "presets": bundle["presetOrder"],
        "scenarios": sorted(scenarios),
        "sample_n_policies": 20_000,
    }
    with (PARITY / "_index.json").open("w", encoding="utf-8") as handle:
        json.dump(index, handle, indent=2)
    print("done")


if __name__ == "__main__":
    main()
