// controls.js — date-bounded controls, actuals only.
//
// Port of `experience/assumptions/resolve.py` plus the per-year composition in
// `experience/simulation/rates.py`. Composition rule (identical to Python):
//
//     multiplier(d) = 1 + (drift_factor - 1) + sum(shock_factor - 1)
//
// every neutral value is therefore an exact no-op and consumes no RNG, and
// volatility noise multiplies the result once per (benefit, year).
//
// Layer contract: nothing in this file may be reached from the expected basis
// (`core/analysis.js`); that is what keeps baseline A/E ≈ 1 while controls move
// the actuals.

import { days, year as isoYear } from "./date.js";

/** Segment window test — inclusive on both ends (`controls._Segment.covers`). */
export function covers(segment, iso) {
  const value = String(iso).slice(0, 10);
  return value >= segment.start_date && value <= segment.end_date;
}

/** Latest covering drift segment wins (`resolve.drift_factor`). */
export function driftFactor(segments, benefit, iso) {
  let factor = 1.0;
  for (const segment of segments ?? []) {
    if (segment.benefit && segment.benefit !== benefit) continue;
    if (!covers(segment, iso)) continue;
    const elapsedDays = days(iso) - days(segment.start_date);
    factor = 1.0 + segment.slope_per_year * (elapsedDays / 365.25);
  }
  return factor;
}

/** Additive excess over 1.0 of every covering shock naming this benefit. */
export function shockExcess(segments, benefit, iso) {
  let excess = 0.0;
  for (const segment of segments ?? []) {
    if (!covers(segment, iso)) continue;
    const factor = segment.factors?.[benefit];
    if (factor === undefined || factor === null) continue;
    excess += factor - 1.0;
  }
  return excess;
}

/**
 * Deterministic multiplier at one date (`simulation/rates.deterministic_multiplier`).
 * Python evaluates this at the calendar-year midpoint, so it is constant within
 * a study year — reproduced exactly.
 */
export function deterministicMultiplier(assumptions, benefit, iso) {
  return (
    1.0 +
    (driftFactor(assumptions.drift, benefit, iso) - 1.0) +
    shockExcess(assumptions.shocks, benefit, iso)
  );
}

/** `YYYY-07-01`: the date Python evaluates drift and shocks at. */
export function yearMidpoint(yearValue) {
  return `${yearValue}-07-01`;
}

/**
 * Per-year volatility sigma (`resolve.volatility_sigma`), sampled by Python at
 * 30 June of the year: a benefit-specific segment beats a global one, and the
 * latest defined covering segment wins within a tier.
 */
export function volatilitySigma(segments, benefit, iso) {
  let global = 0.0;
  let specific = null;
  for (const segment of segments ?? []) {
    if (!covers(segment, iso)) continue;
    if (segment.benefit === null || segment.benefit === undefined) global = segment.sigma;
    else if (segment.benefit === benefit) specific = segment.sigma;
  }
  return specific ?? global;
}

/**
 * Per-(benefit, year) multiplier = deterministic (Jul-1) × noise.
 * `noiseByYear` is the drawn volatility factor map, 1.0 when sigma is 0.
 * Mirrors `claims.generate_claims` lines 92-103.
 */
export function multiplierByYear(assumptions, benefit, years, noiseByYear) {
  return years.map((yearValue) => {
    const mid = yearMidpoint(yearValue);
    const deterministic = deterministicMultiplier(assumptions, benefit, mid);
    const sigma = volatilitySigma(assumptions.volatility, benefit, `${yearValue}-06-30`);
    void sigma; // sigma only decides whether noise was drawn; the factor is passed in
    return deterministic * (noiseByYear?.[yearValue] ?? 1.0);
  });
}

/**
 * Volatility noise factors, drawn in Python's fixed order
 * (`simulation/rates.build_noise_factors`): benefit-major, year-minor, and only
 * when sigma > 0 — so a neutral configuration draws nothing.
 */
export function buildNoiseFactors(assumptions, years, rng, benefits) {
  const result = {};
  for (const benefit of benefits) {
    const perYear = {};
    for (const yearValue of years) {
      const sigma = volatilitySigma(assumptions.volatility, benefit, `${yearValue}-06-30`);
      perYear[yearValue] = sigma > 0 ? rng.normal(1.0, sigma) : 1.0;
    }
    result[benefit] = perYear;
  }
  return result;
}

/**
 * IP recovery multiplier for one claim (`resolve.recovery_multiplier`): keyed by
 * the claim's diagnosis and onset date, latest covering segment wins.
 */
export function recoveryMultiplier(segments, diagnosis, onsetIso) {
  let factor = 1.0;
  for (const segment of segments ?? []) {
    if (!covers(segment, onsetIso)) continue;
    const value = segment.factors?.[diagnosis];
    factor = value === undefined || value === null ? 1.0 : value;
  }
  return factor;
}

/** Non-positive multiplier guard, mirroring the Python SimulationError text. */
export function assertPositiveMultiplier(multipliers, benefit) {
  for (let i = 0; i < multipliers.length; i += 1) {
    if (!(multipliers[i] > 0)) {
      throw new Error(
        `Controls produce a non-positive rate multiplier for ${benefit}; ` +
          "reduce drift slope / shock factors or volatility sigma",
      );
    }
  }
}

export function studyYears(assumptions) {
  const startYear = isoYear(assumptions.study_start);
  const endYear = isoYear(assumptions.study_end);
  const years = [];
  for (let y = startYear; y <= endYear; y += 1) years.push(y);
  return years;
}
