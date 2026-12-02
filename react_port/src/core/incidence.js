// incidence.js — rate lookups shared by the actuals and expected sides.
//
// Same lookup semantics as `experience/rates/incidence_model.py`, which is the
// one place Python distinguishes two behaviours:
//
//   * Death: linear interpolation between the table ages, clamped outside the
//     table range (`np.interp` semantics).
//   * CI / TPD / IP: interpolation *inside* the table range, and the layer's
//     default rate (CI 5.0, TPD 3.0, IP 15.0) outside it.
//
// Rates are per 1 000 exposed person-years. `rateLadder` pre-computes one value
// per integer age so the policy-year grid is a table lookup instead of an
// interpolation per cell.

/** Table ages for a benefit are sorted once per layer (lookup cache). */
const ageCache = new WeakMap();

function tableFor(layer, benefit) {
  if (!layer) return null;
  return (
    layer.incidence_age_tables?.[benefit] ??
    layer.expected_incidence_age_tables?.[benefit] ??
    null
  );
}

function sortedAges(table) {
  let cached = ageCache.get(table);
  if (!cached) {
    cached = Object.keys(table)
      .map(Number)
      .filter(Number.isFinite)
      .sort((a, b) => a - b);
    ageCache.set(table, cached);
  }
  return cached;
}

/** `IncidenceModel.age_rate_array` evaluated at a single age. */
export function ageRate(layer, benefit, age) {
  const table = tableFor(layer, benefit);
  if (!table) return 0;
  const ages = sortedAges(table);
  if (!ages.length) return 0;

  const exact = table[String(age)];
  if (exact !== undefined) return Number(exact);

  const first = ages[0];
  const last = ages[ages.length - 1];

  if (benefit !== "Death") {
    // Lookup semantics: outside the table the layer's default rate applies.
    if (age < first || age > last) return defaultRate(layer, benefit);
  } else if (age <= first) {
    return Number(table[String(first)]);
  } else if (age >= last) {
    return Number(table[String(last)]);
  }

  let lower = first;
  let upper = last;
  for (let i = 0; i < ages.length; i += 1) {
    const candidate = ages[i];
    if (candidate <= age) lower = candidate;
    if (candidate >= age) {
      upper = candidate;
      break;
    }
  }
  if (upper === lower) return Number(table[String(lower)]);
  const t = (age - lower) / (upper - lower);
  return Number(table[String(lower)]) + t * (Number(table[String(upper)]) - Number(table[String(lower)]));
}

/** `incidence_default_rates` / `expected_incidence_default_rates` (Death has none). */
export function defaultRate(layer, benefit) {
  const table = layer?.incidence_default_rates ?? layer?.expected_incidence_default_rates ?? {};
  const value = table[benefit];
  return value === undefined || value === null ? 1.0 : Number(value);
}

/** `IncidenceModel.gender_factor`: the factor applies to females, males are 1.0. */
export function genderFactor(layer, benefit, gender) {
  const factors = layer?.gender_factors ?? {};
  return gender === "Female" ? Number(factors[benefit] ?? 1.0) : 1.0;
}

/**
 * Per-benefit occupation multiplier. Layer A stores `{weight, death_mult, …}`,
 * Layer B stores a flat `{Death, CI, TPD, IP}` map — both shapes are accepted.
 */
export function occupationMultiplier(layer, benefit, occupationClass) {
  const classes = layer?.occupation_classes ?? layer?.occupation_multipliers ?? {};
  const entry = classes[occupationClass];
  if (!entry) return 1.0;
  if (typeof entry === "number") return entry;
  if (entry[benefit] !== undefined) return Number(entry[benefit]);
  const legacy = entry[`${benefit.toLowerCase()}_mult`];
  return legacy === undefined || legacy === null ? 1.0 : Number(legacy);
}

/** One rate (per exposed year, not per thousand) per integer age. */
export function rateLadder(layer, benefit, maxAge = 130) {
  const ladder = new Float64Array(maxAge + 1);
  for (let age = 0; age <= maxAge; age += 1) ladder[age] = ageRate(layer, benefit, age) / 1000;
  return ladder;
}

/** Layer A as stored on the assumptions object. */
export function layerA(assumptions) {
  return assumptions.base_rates;
}

/** Layer B as stored on the assumptions object. */
export function layerB(assumptions) {
  return assumptions.actuarial_assumptions;
}

/** Occupation classes in dict order, with their population weights. */
export function occupationClasses(baseRates) {
  const entries = Object.entries(baseRates?.occupation_classes ?? {});
  return {
    names: entries.map(([name]) => name),
    weights: entries.map(([, spec]) => Number(spec.weight)),
    multiplierFor: (benefit) => entries.map(([name]) => occupationMultiplier(baseRates, benefit, name)),
  };
}

/** Diagnosis mix for a benefit in dict order (`base_rates.diagnosis_mix`). */
export function diagnosisMix(baseRates, benefit) {
  const mix = (baseRates?.diagnosis_mix ?? {})[benefit] ?? {};
  const entries = Object.entries(mix);
  return {
    categories: entries.map(([name]) => name),
    weights: entries.map(([, spec]) => Number(typeof spec === "object" ? spec.weight : spec)),
  };
}

export function specificDiagnoses(baseRates, category) {
  return baseRates?.specific_diagnoses?.[category] ?? [];
}

/** IP recovery curves, Layer A (actuals) keyed by diagnosis. */
export function recoveryCurves(baseRates) {
  return (baseRates?.base_recovery_curves ?? {}).IP ?? {};
}

/** IP recovery curves, Layer B (assumed) — the A/E denominator side. */
export function assumedRecoveryCurves(actuarial) {
  return (actuarial?.assumed_recovery_curves ?? {}).IP ?? {};
}

export function calibrateToTarget(assumptions) {
  const value = assumptions?.actuarial_assumptions?.calibrate_to_target;
  return value === undefined ? true : Boolean(value);
}
