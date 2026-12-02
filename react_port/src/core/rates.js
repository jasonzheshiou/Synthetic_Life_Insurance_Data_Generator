// rates.js — the two rate layers (Layer A base / Layer B actuarial) as one
// numeric view, ported from `src/experience/rates/`.
//
// Python original: `rates/incidence_model.py` (IncidenceModel), with the layer
// definitions in `rates/base_rates.py` (Layer A -> simulated ACTUALS only) and
// `rates/actuarial.py` (Layer B -> the EXPECTED basis only). Everything here is
// read out of the assumptions object (`Assumptions.model_dump(mode="json")`, so
// enum-keyed dicts arrive as strings: `targets["Death"]`,
// `expected_incidence_age_tables.Death["18"]`) — no rate table is hardcoded.
//
// Rate-lookup semantics that the port must reproduce exactly
// (`incidence_model.py:27-56`):
//   * Death  -> `np.interp` over the sorted table ages, clamped outside the
//               range (`age_rate` / `_interpolate_array`). No default rate.
//   * CI/TPD/IP -> `np.interp` INSIDE [minAge, maxAge]; the layer's `default
//               rate` (CI 5.0, TPD 3.0, IP 15.0) OUTSIDE it
//               (`age_rate_array:39-45`). The scalar `age_rate:32` instead does
//               a dict lookup + default, so a non-knot in-range age differs —
//               `ageRate()` mirrors the scalar path, `ageRateInto()` the array
//               path, exactly like Python.
//   * gender factor applies to Female only; Male is always 1.0
//               (`gender_factor:47-50`).
//   * occupation multiplier comes from `occupation_multipliers` /
//               `occupation_classes`; an unknown class is 1.0
//               (`occupation_multiplier:52-56`).

/** Benefit order — Python `domain/enums.py:10-16` (`BenefitType` declaration order). */
export const BENEFITS = Object.freeze(["Death", "CI", "TPD", "IP"]);

/** Python `OccupationSpec.to_multipliers` field order (`base_rates.py:49-56`). */
const OCC_FIELDS = Object.freeze({ Death: "death_mult", CI: "ci_mult", TPD: "tpd_mult", IP: "ip_mult" });

const cache = new WeakMap();

function numberOr(value, fallback) {
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n : fallback;
}

/** Layer A `occupation_classes` -> `{ class: {Death, CI, TPD, IP} }` (dict order kept). */
function occupationMultipliersFromClasses(classes) {
  const out = {};
  for (const [name, spec] of Object.entries(classes ?? {})) {
    const multipliers = {};
    for (const benefit of BENEFITS) {
      multipliers[benefit] = numberOr(spec?.[OCC_FIELDS[benefit]], 1.0);
    }
    out[name] = multipliers;
  }
  return out;
}

/**
 * Accept either a normalised layer (`{ageTables, defaultRates, genderFactors,
 * occupationMultipliers}`) or a raw assumptions sub-dict — Layer A dumps use
 * `incidence_age_tables` + `occupation_classes`, Layer B uses
 * `expected_incidence_age_tables` + `occupation_multipliers`
 * (`base_rates.py:75-99`, `actuarial.py:30-52`).
 */
function normaliseLayer(layer) {
  if (!layer || typeof layer !== "object") {
    return { ageTables: {}, defaultRates: {}, genderFactors: {}, occupationMultipliers: {} };
  }
  if (layer.ageTables) return layer;
  const ageTables = layer.incidence_age_tables ?? layer.expected_incidence_age_tables ?? {};
  const defaultRates = layer.incidence_default_rates ?? layer.expected_incidence_default_rates ?? {};
  let occupationMultipliers = layer.occupation_multipliers;
  if (!occupationMultipliers && layer.occupation_classes) {
    occupationMultipliers = occupationMultipliersFromClasses(layer.occupation_classes);
  }
  return {
    ageTables,
    defaultRates: defaultRates ?? {},
    genderFactors: layer.gender_factors ?? {},
    occupationMultipliers: occupationMultipliers ?? {},
  };
}

/**
 * `np.interp(x, xs, ys)` for ascending integer knots (`incidence_model.py:74-77`
 * plus numpy's clamp at both ends). Knots are integers in every shipped table,
 * so `x` equal to a knot returns that knot's rate bit-for-bit.
 */
function interpAt(x, xs, ys) {
  const n = xs.length;
  if (n === 0) return Number.NaN;
  if (x <= xs[0]) return ys[0];
  if (x >= xs[n - 1]) return ys[n - 1];
  // Binary search for the interval xs[i] <= x < xs[i + 1].
  let lo = 0;
  let hi = n - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] <= x) lo = mid;
    else hi = mid;
  }
  const span = xs[lo + 1] - xs[lo];
  const slope = span === 0 ? 0 : (ys[lo + 1] - ys[lo]) / span;
  return ys[lo] + slope * (x - xs[lo]);
}

/**
 * Build the shared numeric view of one rate layer.
 * (`rates/incidence_model.py:18-56`; this is what `BaseRates.incidence_model`
 * and `ActuarialAssumptions.incidence_model` produce in Python.)
 *
 * @param {object} layer normalised layer or raw `base_rates` /
 *   `actuarial_assumptions` dump.
 * @returns {{ageRate: Function, ageRateInto: Function, genderFactor: Function,
 *   occupationMultiplier: Function, defaultRate: Function, table: Function}}
 */
export function makeIncidenceModel(layer) {
  const source = normaliseLayer(layer);
  const compiled = {};
  for (const benefit of BENEFITS) {
    const raw = source.ageTables[benefit] ?? {};
    const entries = [];
    for (const [age, rate] of Object.entries(raw)) {
      const a = Number(age);
      const r = Number(rate);
      if (Number.isFinite(a) && Number.isFinite(r)) entries.push([a, r]);
    }
    // `sorted(table)` in `_interpolate` / `age_rate_array`.
    entries.sort((a, b) => a[0] - b[0]);
    compiled[benefit] = {
      ages: Float64Array.from(entries, (e) => e[0]),
      rates: Float64Array.from(entries, (e) => e[1]),
      exact: new Map(entries),
      fallback: numberOr(source.defaultRates[benefit], 1.0),
      genderFactor: numberOr(source.genderFactors[benefit], 1.0),
      table: raw,
    };
  }
  const of = (benefit) => compiled[benefit] ?? {
    ages: new Float64Array(0),
    rates: new Float64Array(0),
    exact: new Map(),
    fallback: 1.0,
    genderFactor: 1.0,
    table: {},
  };
  const isDeath = (benefit) => benefit === "Death";

  return {
    /** Rate per 1 000 at `age` — mirrors `IncidenceModel.age_rate` (scalar). */
    ageRate(benefit, age) {
      const c = of(benefit);
      if (isDeath(benefit)) return interpAt(age, c.ages, c.rates);
      const hit = c.exact.get(age);
      return hit === undefined ? c.fallback : hit;
    },

    /**
     * Vectorised rate per 1 000 — mirrors `IncidenceModel.age_rate_array`.
     * Death interpolates and clamps; the others interpolate inside the table
     * range and use `defaultRate(benefit)` outside it.
     *
     * @param {string} benefit
     * @param {ArrayLike<number>} ages attained ages (integers in practice)
     * @param {Float64Array} [out] destination, allocated when omitted
     * @returns {Float64Array} `out`
     */
    ageRateInto(benefit, ages, out) {
      const c = of(benefit);
      const n = ages.length;
      const target = out && out.length >= n ? out : new Float64Array(n);
      const death = isDeath(benefit);
      for (let i = 0; i < n; i += 1) {
        const age = Number(ages[i]);
        if (death) {
          target[i] = interpAt(age, c.ages, c.rates);
        } else if (c.ages.length && age >= c.ages[0] && age <= c.ages[c.ages.length - 1]) {
          target[i] = interpAt(age, c.ages, c.rates);
        } else {
          target[i] = c.fallback;
        }
      }
      return target;
    },

    /** Female/male factor for one gender string (`gender_factor:47-50`). */
    genderFactor(benefit, gender) {
      return gender === "Female" ? of(benefit).genderFactor : 1.0;
    },

    /** Per-benefit occupation multiplier; unknown class -> 1.0. */
    occupationMultiplier(benefit, occupationClass) {
      const entry = source.occupationMultipliers[occupationClass];
      if (!entry) return 1.0;
      const value = entry[benefit];
      return value === undefined || value === null ? 1.0 : Number(value);
    },

    /** Fallback rate for ages missing from the table (`incidence_model.py:44`). */
    defaultRate(benefit) {
      return of(benefit).fallback;
    },

    /** The raw `{age: rate}` dict from the assumptions (read-only). */
    table(benefit) {
      return of(benefit).table;
    },
  };
}

/** Compile a layer at most once per layer object (`layerA`/`layerB` are called
 * per benefit and per pipeline stage; the tables never change underneath us). */
function cachedLayer(key, tag, build) {
  if (!key || typeof key !== "object") return build();
  let tags = cache.get(key);
  if (!tags) {
    tags = new Map();
    cache.set(key, tags);
  }
  if (!tags.has(tag)) tags.set(tag, build());
  return tags.get(tag);
}

/** Layer B-shaped object out of `assumptions.actuarial_assumptions`. */
function actuarialOf(assumptions) {
  return assumptions?.actuarial_assumptions ?? {};
}

/**
 * Layer A incidence model — `assumptions.base_rates.incidence_model`
 * (`base_rates.py:89-99`). Drives simulated ACTUALS only.
 */
export function layerA(assumptions) {
  const base = assumptions?.base_rates ?? {};
  return cachedLayer(base, "A", () => makeIncidenceModel(base));
}

/**
 * Layer B incidence model — `assumptions.actuarial_assumptions.incidence_model`
 * (`actuarial.py:44-52`). The ONLY basis for Expected.
 */
export function layerB(assumptions) {
  const actuarial = actuarialOf(assumptions);
  return cachedLayer(actuarial, "B", () => makeIncidenceModel(actuarial));
}

/**
 * Raw Female/male factor configured for one benefit — Python
 * `gender_factors.get(benefit, 1.0)` (`incidence_model.py:49`). Male is 1.0 by
 * definition, so this single number is the whole gender adjustment.
 */
export function genderFactorsOf(layer, benefit) {
  const source = normaliseLayer(layer);
  return numberOr(source.genderFactors?.[benefit], 1.0);
}

/**
 * Layer A occupation classes with selection weight + multipliers, in dict order
 * (`base_rates.occupation_classes`, `base_rates.py:120`).
 *
 * @returns {Array<{name: string, weight: number, Death: number, CI: number, TPD: number, IP: number}>}
 */
export function occupationClasses(baseRates) {
  const classes = baseRates?.occupation_classes ?? {};
  return Object.entries(classes).map(([name, spec]) => ({
    name,
    weight: numberOr(spec?.weight, 0),
    Death: numberOr(spec?.death_mult, 1.0),
    CI: numberOr(spec?.ci_mult, 1.0),
    TPD: numberOr(spec?.tpd_mult, 1.0),
    IP: numberOr(spec?.ip_mult, 1.0),
  }));
}

/**
 * Diagnosis-category mix for one benefit, in dict order
 * (`base_rates.diagnosis_mix[benefit]`, `base_rates.py:121-125`).
 *
 * @returns {{categories: string[], weights: number[]}}
 */
export function diagnosisMix(baseRates, benefit) {
  const mix = baseRates?.diagnosis_mix?.[benefit] ?? {};
  const categories = [];
  const weights = [];
  for (const [category, spec] of Object.entries(mix)) {
    categories.push(category);
    weights.push(numberOr(spec?.weight, 0));
  }
  return { categories, weights };
}

/** Specific diagnoses available under one category (`base_rates.specific_diagnoses`). */
export function specificDiagnoses(baseRates, category) {
  const list = baseRates?.specific_diagnoses?.[category];
  return Array.isArray(list) ? [...list] : [];
}

/**
 * Layer A monthly recovery curves, IP only — `base_rates.base_recovery_curves`
 * (`base_rates.py:126-129`, seeded from `IP_RECOVERY_CURVES_RAW`). Diagnosis
 * dict order is the order termination A/E rows are emitted in
 * (`analysis/termination.py:98`).
 *
 * @returns {{[diagnosis: string]: number[]}}
 */
export function recoveryCurves(baseRates) {
  const curves = baseRates?.base_recovery_curves ?? {};
  return curves.IP ?? curves.ip ?? firstBenefitDict(curves) ?? {};
}

/**
 * Layer B assumed recovery curves, IP only — `actuarial_assumptions.assumed_recovery_curves`
 * (`actuarial.py:39`, `termination.py:96`).
 *
 * @returns {{[diagnosis: string]: number[]}}
 */
export function assumedRecoveryCurves(actuarial) {
  const curves = actuarial?.assumed_recovery_curves ?? {};
  return curves.IP ?? curves.ip ?? firstBenefitDict(curves) ?? {};
}

function firstBenefitDict(curves) {
  for (const value of Object.values(curves)) {
    if (value && typeof value === "object") return value;
  }
  return null;
}

/**
 * `actuarial_assumptions.calibrate_to_target` (default true) — when set, Layer-B
 * expectations are scaled so they sum to the benefit target
 * (`simulation/benchmarks.py:68-71`, `analysis/expected.py` docstring).
 */
export function calibrateToTarget(assumptions) {
  const value = actuarialOf(assumptions).calibrate_to_target;
  return value === undefined ? true : Boolean(value);
}
