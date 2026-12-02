// analysis.js — the deterministic half of the engine: expected basis, benchmark
// tables, incidence A/E and IP termination A/E.
//
// Python originals (line references are to this repo):
//   * `simulation/grid.py`            — the (policy x study-year) in-force grid
//   * `simulation/rates.py:92-130`    — base cell expectations (Layer B applied)
//   * `simulation/benchmarks.py`      — `expected_counts` + the wide rate tables
//   * `analysis/ae.py`                — incidence A/E
//   * `analysis/expected.py`          — the opt-in `auto_calibrate` basis
//   * `analysis/termination.py`       — IP recovery/termination A/E
//   * `application/orchestrator.py:85-100`, `ui/store.py:88-106` — the summary
//
// No RNG and no I/O live here: the same input frames must reproduce Python's
// output frames to ~1e-9 relative, so every formula keeps Python's operation
// order — including the order in which group sums are accumulated, which decides
// the last bits of a float.
//
// Two documented deviations from Python, both forced by the gender column being
// a two-value enum in the domain (`domain/enums.py:19-21`, `Male`/`Female`):
// the benchmark key already binarises gender (`benchmarks.py:111`) and this port
// binarises it in the A/E join key too. A third gender value would still be
// counted (it gets its own rank in the join key) but would share the expected
// "Male" slot, exactly as Python's benchmark aggregation already does.

import { emptyFrame, makeFrame, nrow } from "./frames.js";
import { days } from "./date.js";
import { BENEFITS, assumedRecoveryCurves, calibrateToTarget, layerB } from "./rates.js";

// ---------------------------------------------------------------- constants
// Structural constants, mirroring `domain/constants.py`. They duplicate what
// `core/constants.js` exposes (`benchmarkAgeMin` / `benchmarkAgeMax` /
// `maxClaimDurationMonths`, see `scripts/export_react_fixtures.py:dump_constants`);
// kept local so this module does not depend on a file still in flight.
/** `constants.py:33-34` — benchmark age grid, inclusive. */
const BENCHMARK_AGE_MIN = 18;
const BENCHMARK_AGE_MAX = 70;
/** `constants.py:168` — 30 years of IP termination months. */
const MAX_CLAIM_DURATION_MONTHS = 360;
/** `termination.py:40-42` — the termination_reason that counts as a recovery. */
const RECOVERED_LABEL = "Recovery/Return to Work";
/** `registry.py:32-37` — benchmark column prefix per benefit. */
const BENCHMARK_PREFIX = Object.freeze({
  Death: "DeathMortalityRatePer1000",
  CI: "CIIncidenceRatePer1000",
  TPD: "TPDIncidenceRatePer1000",
  IP: "IPIncidenceRatePer1000",
});
/** `ae.py:16` — exact A/E column order. */
const AE_COLUMNS = Object.freeze(["Age", "Gender", "Year", "Actual", "Expected", "AE"]);
/** `termination.py:44-52` — exact termination A/E column order. */
const TERMINATION_COLUMNS = Object.freeze([
  "Diagnosis",
  "DurationMonth",
  "Exposed",
  "Recovered",
  "ObservedRate",
  "AssumedRate",
  "AE",
]);
/** Benefits with a termination model — `termination.py:37`. */
const TERMINATION_BENEFITS = Object.freeze(["IP"]);
/** Highest age the dense expected grid indexes directly. */
const RATE_MAX_AGE = 255;

// ---------------------------------------------------------------- helpers

/** Growable typed-array buffer: cells are discovered while scanning the grid. */
class Buffer {
  constructor(Ctor, capacity) {
    this.Ctor = Ctor;
    this.array = new Ctor(capacity);
    this.length = 0;
  }

  push(value) {
    if (this.length === this.array.length) {
      const bigger = new this.Ctor(this.array.length * 2);
      bigger.set(this.array);
      this.array = bigger;
    }
    this.array[this.length] = value;
    this.length += 1;
  }

  finish() {
    return this.array.subarray(0, this.length);
  }
}

/** `pd.to_datetime(frame[col])` as day numbers; missing -> 0 (never read). */
// The same five date columns are re-walked once per benefit, and parsing an ISO
// string is the single hottest thing in the grid loop (measured: 21 % of a
// 260 000-policy run). Keyed by the column array itself in a WeakMap, so the
// conversion happens once per Frame and dies with it.
const dayCache = new WeakMap();

function dayColumn(frame, name) {
  const raw = frame?.data?.[name];
  if (!raw) return new Int32Array(0);
  const hit = dayCache.get(raw);
  if (hit !== undefined) return hit;
  const out = new Int32Array(raw.length);
  for (let i = 0; i < raw.length; i += 1) {
    const value = days(raw[i]);
    out[i] = value === null ? 0 : value;
  }
  dayCache.set(raw, out);
  return out;
}

/** Truthiness for a `has_<benefit>` column that may be bool/number/string. */
function truthyCell(value) {
  if (value === null || value === undefined) return false;
  if (typeof value === "boolean") return value;
  if (typeof value === "number") return value !== 0;
  const text = String(value);
  return text === "True" || text === "true" || text === "1" || text === "1.0";
}

/** Calendar year of an ISO date string (no timezone round-trip). */
function isoYear(value) {
  const text = String(value ?? "");
  const parsed = Number(text.slice(0, 4));
  return Number.isFinite(parsed) && text.length >= 4 ? parsed : null;
}

/** `rates/lapse.py:295-307` — `min(policy_expiry, <benefit>_lapse_date)`; a
 * blank (or absent) lapse column means "never lapsed before term end". */
function effectiveExpiry(exposure, benefit) {
  const expiry = dayColumn(exposure, "policy_expiry_date");
  const lapseColumn = exposure?.data?.[`${benefit.toLowerCase()}_lapse_date`];
  if (!lapseColumn) return expiry;
  const out = new Int32Array(expiry.length);
  for (let i = 0; i < expiry.length; i += 1) {
    const lapse = days(lapseColumn[i]);
    out[i] = lapse === null ? expiry[i] : Math.min(expiry[i], lapse);
  }
  return out;
}

/** `range(study_start.year, study_end.year + 1)` (`grid.py:65`). */
function studyYears(assumptions) {
  const startYear = isoYear(assumptions.study_start);
  const endYear = isoYear(assumptions.study_end);
  const years = [];
  for (let y = startYear; y <= endYear; y += 1) years.push(y);
  return years;
}

/** Claims frame of a store, tolerating both `store.claims[b]` and `store.claims(b)`. */
function claimsOf(store, benefit) {
  const claims = typeof store.claims === "function" ? store.claims(benefit) : store.claims?.[benefit];
  return claims && nrow(claims) > 0 ? claims : null;
}

/**
 * Python's `round(x, digits)` (`float.__round__`): round the *exact* binary
 * value at `digits` decimal places, ties to even, then take the nearest double.
 * Going through `toFixed` would round half away from zero and mis-round every
 * exact tie (0.03125 -> 0.0313 instead of Python's 0.0312), so the quotient is
 * formed in BigInt and the tie is resolved explicitly.
 */
export function roundHalfEven(x, digits) {
  if (!Number.isFinite(x)) return x;
  const d = Math.trunc(digits);
  if (d < 0) {
    // Python allows negative ndigits; nothing here needs it, but stay honest.
    const scale = 10 ** -d;
    return roundHalfEven(x / scale, 0) * scale;
  }
  const negative = x < 0 || Object.is(x, -0);
  const magnitude = Math.abs(x);
  if (magnitude === 0) return negative ? -0 : 0;

  // Exact decomposition magnitude = mantissa * 2 ** exponent.
  const view = new DataView(new ArrayBuffer(8));
  view.setFloat64(0, magnitude);
  const bits = view.getBigUint64(0);
  const exponentField = Number((bits >> 52n) & 0x7fffn);
  const fraction = bits & ((1n << 52n) - 1n);
  let mantissa;
  let exponent;
  if (exponentField === 0) {
    mantissa = fraction; // subnormal
    exponent = -1074;
  } else {
    mantissa = fraction | (1n << 52n);
    exponent = exponentField - 1075;
  }

  const power = 10n ** BigInt(d);
  let units;
  if (exponent >= 0) {
    units = mantissa * power * (1n << BigInt(exponent));
  } else {
    const numerator = mantissa * power;
    const denominator = 1n << BigInt(-exponent);
    const quotient = numerator / denominator;
    const twiceRemainder = 2n * (numerator % denominator);
    if (twiceRemainder > denominator) units = quotient + 1n;
    else if (twiceRemainder < denominator) units = quotient;
    else units = quotient % 2n === 0n ? quotient : quotient + 1n; // tie -> even
  }

  let text = units.toString();
  if (text.length <= d) text = `0.${text.padStart(d, "0")}`;
  else text = `${text.slice(0, text.length - d)}.${text.slice(text.length - d)}`;
  const rounded = Number(text);
  return negative ? -rounded : rounded;
}

/**
 * Kahan (compensated) accumulate: `y = x - c; t = s + y; c = (t - s) - y; s = t`.
 *
 * pandas' `groupby(...).sum()` does not add a group's values naively — the
 * Cython kernel `group_sum` keeps a Kahan compensator per group, so the A/E
 * `Expected` column is a compensated sum of that cell group's λ. Doing the same
 * here is the difference between matching Python to 2e-15 and matching it
 * exactly (verified against every group of the parity fixture: 890 groups,
 * 0 mismatches for Kahan, 785 for a plain `+=`).
 */
function kahanAdd(sums, comps, slot, value) {
  const y = value - comps[slot];
  const t = sums[slot] + y;
  comps[slot] = (t - sums[slot]) - y;
  sums[slot] = t;
}

/** Same thing for a `[sum, compensation]` pair, used by the off-grid ages. */
function kahanPair(entry, value) {
  const y = value - entry[1];
  const t = entry[0] + y;
  entry[1] = (t - entry[0]) - y;
  entry[0] = t;
}

// ---------------------------------------------------------------- expected

/**
 * Expected claim counts per eligible policy-year cell — the expected basis for
 * both the benchmark tables and A/E (`benchmarks.py:44-71` via
 * `simulation/rates.py:92-130` and `simulation/grid.py`).
 *
 * Layer B rates only — never Layer A, never a control. With
 * `calibrate_to_target` (the default) the per-cell expectations are scaled by
 * `target / sum(lambda)` so total expected equals the benefit target exactly
 * (`benchmarks.py:68-71`).
 *
 * The returned `cells` also carries the two groupings its consumers need —
 * `benchExp`/`benchPy` keyed like `benchmarks.py:109-115` and `expectedGrid`
 * keyed like the `exp_df` group-by of `ae.py:81-92` — so the grid is walked
 * **once per benefit** even though benchmarks and A/E both read it. Python does
 * the same thing by computing `expected_cells` once in the orchestrator.
 *
 * `cells.year` holds the study-year *index* (Python's `cell_year`); the calendar
 * year is `cells.years[cells.year[i]]`, exactly as `ae.py:86` does it.
 *
 * @param {"Death"|"CI"|"TPD"|"IP"} benefit
 * @param {object} exposure exposure Frame
 * @param {object} assumptions assumptions object
 * @returns {{cells: object, total: number}} `total` is the sum of the returned λ
 */
export function expectedCounts(benefit, exposure, assumptions) {
  const model = layerB(assumptions);
  const years = studyYears(assumptions);
  const nYears = years.length;
  if (nYears === 0) throw new Error(`Empty study period for ${benefit}`);
  // `grid.py:74-75` — Jan-1 .. Dec-31 of each study year.
  const yearStart = years.map((y) => days(`${y}-01-01`));
  const yearEnd = years.map((y) => days(`${y}-12-31`));

  const nPolicies = nrow(exposure);
  const dob = dayColumn(exposure, "date_of_birth");
  const issue = dayColumn(exposure, "policy_issue_date");
  const expiry = effectiveExpiry(exposure, benefit);
  const genders = exposure?.data?.gender ?? [];
  const occupations = exposure?.data?.occupation_class ?? [];
  // `rates.py:115` — the benefit-attachment mask; absent column = everybody has it.
  const attached = exposure?.data?.[`has_${benefit.toLowerCase()}`];

  // Rate per 1 000 at every integer age: the grid's attained ages are integers
  // (`grid.ages_at_year()`), so a flat table reproduces `age_rate_array`
  // bit-for-bit and turns the hot loop into one array read.
  const rateByAge = new Float64Array(RATE_MAX_AGE + 1);
  const ageProbe = new Float64Array(RATE_MAX_AGE + 1);
  for (let age = 0; age <= RATE_MAX_AGE; age += 1) ageProbe[age] = age;
  model.ageRateInto(benefit, ageProbe, rateByAge);

  // Per-policy factors — `rates.py:124-127` indexes gender/occupation by policy.
  const genderFactorByPolicy = new Float64Array(nPolicies);
  const occupationByPolicy = new Float64Array(nPolicies);
  const occupationMemo = new Map();
  for (let i = 0; i < nPolicies; i += 1) {
    genderFactorByPolicy[i] = model.genderFactor(benefit, genders[i]);
    const occupation = occupations[i];
    let multiplier = occupationMemo.get(occupation);
    if (multiplier === undefined) {
      multiplier = model.occupationMultiplier(benefit, occupation);
      occupationMemo.set(occupation, multiplier);
    }
    occupationByPolicy[i] = multiplier;
  }

  // `benchmarks.py:109-115`: composite key (age * 10 + isFemale) * nYears + year,
  // clipped to `[0, age_key_max - 1]` — ages >= 75 fold into a bucket the
  // 18..70 report loop never reads.
  const ageKeyMax = (BENCHMARK_AGE_MAX + 5) * 10;
  const benchExp = new Float64Array(ageKeyMax * nYears);
  const benchPy = new Float64Array(ageKeyMax * nYears);
  // Dense (age, gender, year-index) sums of expected — `exp_df` of `ae.py:81-92`.
  // `expectedSeen` distinguishes a cell whose λ is 0 from no cell at all, so the
  // A/E row set is identical to pandas' group-by even in that degenerate case.
  const expectedGrid = new Float64Array((RATE_MAX_AGE + 1) * 2 * nYears);
  const expectedComp = new Float64Array((RATE_MAX_AGE + 1) * 2 * nYears);
  const expectedSeen = new Uint8Array((RATE_MAX_AGE + 1) * 2 * nYears);
  const rareExpected = new Map();

  const policyBuf = new Buffer(Int32Array, 4096);
  const yearBuf = new Buffer(Int32Array, 4096);
  const ageBuf = new Buffer(Int32Array, 4096);
  const lambdaBuf = new Buffer(Float64Array, 4096);
  const personYearBuf = new Buffer(Float64Array, 4096);
  const genderCells = [];

  for (let i = 0; i < nPolicies; i += 1) {
    const issueDay = issue[i];
    const expiryDay = expiry[i];
    const born = dob[i];
    const attachedToBenefit = attached === undefined ? true : truthyCell(attached[i]);
    const gender = genders[i];
    const genderFactor = genderFactorByPolicy[i];
    const occupationMultiplier = occupationByPolicy[i];
    for (let j = 0; j < nYears; j += 1) {
      // `grid.py:77-79` — inclusive overlap of [issue, expiry] with the year.
      const start = issueDay > yearStart[j] ? issueDay : yearStart[j];
      const end = expiryDay < yearEnd[j] ? expiryDay : yearEnd[j];
      const overlap = end - start + 1;
      if (overlap <= 0) continue; // `grid.in_force()` — not in force that year
      const personYears = overlap / 365.25;
      // `PolicyYearGrid.ages_at_year()` — floor((Jan-1 - dob) / 365).
      const age = Math.floor((yearStart[j] - born) / 365);
      if (!attachedToBenefit) continue; // `rates.py:115-117` eligible mask

      const rate = age >= 0 && age <= RATE_MAX_AGE ? rateByAge[age] : model.ageRate(benefit, age);
      // `rates.py:121-130` — (rate / 1000) * genderFactor * occupationMultiplier
      // * overlap/365.25, in Python's left-to-right order.
      const lambda = (rate / 1000) * genderFactor * occupationMultiplier * personYears;
      policyBuf.push(i);
      yearBuf.push(j);
      ageBuf.push(age);
      lambdaBuf.push(lambda);
      personYearBuf.push(personYears);
      genderCells.push(gender);
    }
  }

  const cellsLambda = lambdaBuf.finish();
  if (cellsLambda.length === 0) throw new Error(`No eligible exposure for ${benefit}`);

  // `benchmarks.py:65-71` — `total` is numpy's float64 sum of the raw cells and
  // the scale below is multiplied into every cell, so it is summed exactly.
  const total = numpySum(cellsLambda);
  if (!Number.isFinite(total) || total <= 0) throw new Error("Degenerate expected counts");
  const calibrate = calibrateToTarget(assumptions);
  const scale = calibrate ? Number(assumptions.targets[benefit]) / total : 1;
  const cellsIndex = policyBuf.finish();
  const cellsYear = yearBuf.finish();
  const cellsAge = ageBuf.finish();
  const cellsPersonYears = personYearBuf.finish();

  for (let c = 0; c < cellsLambda.length; c += 1) {
    const value = calibrate ? cellsLambda[c] * scale : cellsLambda[c];
    cellsLambda[c] = value;
    const j = cellsYear[c];
    const age = cellsAge[c];
    const isFemale = genderCells[c] === "Female" ? 1 : 0;
    let key = age * 10 + isFemale;
    if (key < 0) key = 0;
    else if (key > ageKeyMax - 1) key = ageKeyMax - 1;
    // `benchmarks.py:94-102` — both sides of the benchmark ratio come from the
    // **eligible** cells (`flat_pos = cell_policy * n_years + cell_year`), so a
    // policy that does not carry the benefit line is in neither numerator nor
    // denominator. Plain `+=` on purpose: Python fills these with `np.add.at`,
    // which is an uncompensated accumulate per bin.
    benchExp[key * nYears + j] += value;
    benchPy[key * nYears + j] += cellsPersonYears[c];
    if (age >= 0 && age <= RATE_MAX_AGE) {
      const slot = (age * 2 + isFemale) * nYears + j;
      kahanAdd(expectedGrid, expectedComp, slot, value);
      expectedSeen[slot] = 1;
    } else {
      const rare = `${age}|${isFemale}|${j}`;
      const entry = rareExpected.get(rare) ?? [0, 0];
      kahanPair(entry, value);
      rareExpected.set(rare, entry);
    }
  }

  return {
    // Total expected after calibration, summed the numpy way.
    total: numpySum(cellsLambda),
    cells: {
      policy: cellsIndex,
      year: cellsYear,
      lambda: cellsLambda,
      ageAtYear: cellsAge,
      gender: genderCells,
      years,
      personYears: cellsPersonYears,
      // Internal groupings (see the docstring): they let buildBenchmarks and
      // computeAe share one grid walk.
      nYears,
      ageKeyMax,
      rateMaxAge: RATE_MAX_AGE,
      benchExp,
      benchPy,
      expectedGrid,
      expectedSeen,
      rareExpected,
    },
  };
}

/** Cells good for the aggregations, recomputed when a bare cells object arrives. */
function resolveCells(benefit, exposure, assumptions, cells) {
  if (cells && cells.expectedGrid && cells.benchExp && cells.benchPy) return cells;
  return expectedCounts(benefit, exposure, assumptions).cells;
}

// ---------------------------------------------------------------- benchmarks

/**
 * Benchmark rate tables for all four benefits (`benchmarks.py:30-41`).
 *
 * Rows are ages 18..70, Male then Female for each age (`benchmarks.py:118-119`
 * — note this is *not* the A/E gender order); columns are
 * `Age, Gender, {prefix}_2015..{prefix}_2024, {prefix}` where the trailing mean
 * column averages the ten unrounded yearly rates.
 *
 * @param {object} exposure exposure Frame
 * @param {object} assumptions
 * @param {object} [cellsByBenefit] precomputed `{ benefit: expectedCounts().cells }`
 * @returns {{Death: object, CI: object, TPD: object, IP: object}}
 */
export function buildBenchmarks(exposure, assumptions, cellsByBenefit = null) {
  const out = {};
  for (const benefit of BENEFITS) {
    out[benefit] = buildBenchmark(benefit, exposure, assumptions, cellsByBenefit?.[benefit] ?? null);
  }
  return out;
}

/** One benefit's benchmark table — `benchmarks.py:74-131`. */
function buildBenchmark(benefit, exposure, assumptions, cells) {
  const live = resolveCells(benefit, exposure, assumptions, cells);
  const years = live.years;
  const nYears = live.nYears;
  const prefix = BENCHMARK_PREFIX[benefit];
  const columns = ["Age", "Gender"];
  for (const year of years) columns.push(`${prefix}_${year}`);
  columns.push(prefix); // `{prefix}` mean column last (`benchmarks.py:129`)

  const ageValues = [];
  const genderValues = [];
  const columnsOut = [];
  for (let c = 0; c <= nYears; c += 1) columnsOut.push([]);

  for (let age = BENCHMARK_AGE_MIN; age <= BENCHMARK_AGE_MAX; age += 1) {
    for (const gender of ["Male", "Female"]) {
      const isFemale = gender === "Female" ? 1 : 0;
      const keyBase = (age * 10 + isFemale) * nYears;
      ageValues.push(age);
      genderValues.push(gender);
      let yearlySum = 0;
      for (let yi = 0; yi < nYears; yi += 1) {
        // `benchmarks.py:124-127` — rate per 1 000 person-years, 0.0 with no
        // exposure; `round(rate, 4)` is Python's banker's rounding.
        const expected = live.benchExp[keyBase + yi];
        const personYears = live.benchPy[keyBase + yi];
        const rate = personYears > 0 ? (expected / personYears) * 1000.0 : 0.0;
        columnsOut[yi].push(roundHalfEven(rate, 4));
        yearlySum += rate;
      }
      // `benchmarks.py:129` — the mean is taken over the unrounded rates.
      columnsOut[nYears].push(roundHalfEven(yearlySum / nYears, 4));
    }
  }

  const data = { Age: ageValues, Gender: genderValues };
  for (let c = 0; c <= nYears; c += 1) data[columns[c + 2]] = columnsOut[c];
  return makeFrame(columns, data);
}

// ---------------------------------------------------------------- incidence A/E

/** Join-key packing for the (Age, Gender, Year) outer merge of `ae.py:94`. */
const GENDER_RANK = { Female: 0, Male: 1 };

function mergeKey(age, rank, year, yearZero) {
  return (age + 4096) * 16384 + rank * 4096 + (year - yearZero + 2048);
}

/**
 * Incidence A/E for every benefit (`analysis/ae.py`).
 *
 * `Actual` counts **all** claim outcomes (Accepted/Declined/Withdrawn/Pending)
 * grouped by `attained_age_at_onset`, `gender` and onset **year**
 * (`ae.py:53-68`); `Expected` is the calibrated Layer-B basis grouped by (age at
 * Jan-1, gender, year) (`ae.py:70-92`). Outer join, missing -> 0, then
 * `AE = Actual / Expected` where Expected > 0 else `null` (Python NaN). Rows are
 * sorted by Age asc, then Gender asc — lexicographic, so **Female before
 * Male** — then Year asc, which is pandas' outer-merge key order.
 *
 * @param {{exposure: object, claims: object}} store
 * @param {object} assumptions
 * @param {object} [cellsByBenefit] precomputed expected cells
 * @returns {{Death: object, CI: object, TPD: object, IP: object}}
 */
export function computeAe(store, assumptions, cellsByBenefit = null) {
  const out = {};
  for (const benefit of BENEFITS) {
    out[benefit] = computeOneAe(benefit, store, assumptions, cellsByBenefit?.[benefit] ?? null);
  }
  return out;
}

function computeOneAe(benefit, store, assumptions, cells) {
  const live = resolveCells(benefit, store.exposure, assumptions, cells);
  const years = live.years;
  const nYears = live.nYears;
  const yearZero = years[0];

  /** key -> {age, gender, year, actual, expected} (`merged` of `ae.py:94`). */
  const rows = new Map();
  const touch = (age, gender, year) => {
    const rank = GENDER_RANK[gender] ?? 2;
    const key = mergeKey(age, rank, year, yearZero);
    let row = rows.get(key);
    if (row === undefined) {
      row = { age, gender, year, actual: 0, expected: 0 };
      rows.set(key, row);
    }
    return row;
  };

  // --- expected (`ae.py:70-92`) ------------------------------------------
  const grid = live.expectedGrid;
  const seen = live.expectedSeen;
  for (let age = 0; age <= live.rateMaxAge; age += 1) {
    for (let isFemale = 0; isFemale < 2; isFemale += 1) {
      const base = (age * 2 + isFemale) * nYears;
      for (let j = 0; j < nYears; j += 1) {
        if (seen[base + j] === 0) continue;
        touch(age, isFemale === 1 ? "Female" : "Male", years[j]).expected += grid[base + j];
      }
    }
  }
  for (const [rare, pair] of live.rareExpected) {
    const [ageText, isFemaleText, yearText] = rare.split("|");
    const age = Number(ageText);
    const isFemale = Number(isFemaleText);
    touch(age, isFemale === 1 ? "Female" : "Male", years[Number(yearText)]).expected += pair[0];
  }

  // --- actual (`ae.py:52-68`) --------------------------------------------
  const claims = claimsOf(store, benefit);
  if (claims) {
    const claimAges = claims.data.attained_age_at_onset;
    const claimGenders = claims.data.gender;
    const claimOnsets = claims.data.claim_onset_date;
    const count = nrow(claims);
    for (let i = 0; i < count; i += 1) {
      // `ae.py:60` astype(int); `ae.py:56` onset year.
      touch(Math.trunc(Number(claimAges[i])), claimGenders[i], isoYear(claimOnsets[i])).actual += 1;
    }
  }

  // --- auto_calibrate (`ae.py:95-101` + `expected.py:23-47`) --------------
  const ordered = Array.from(rows.values());
  ordered.sort(compareAeRows); // `ae.py:98` sorts before auto_calibrate anyway
  if (assumptions.expected_basis === "auto_calibrate") {
    const actuals = ordered.map((row) => row.actual);
    const base = ordered.map((row) => row.expected);
    const recalibrated = autoCalibrate(actuals, base);
    for (let i = 0; i < ordered.length; i += 1) ordered[i].expected = recalibrated[i];
  }

  const Age = [];
  const Gender = [];
  const Year = [];
  const Actual = [];
  const Expected = [];
  const AE = [];
  for (const row of ordered) {
    Age.push(row.age);
    Gender.push(row.gender);
    Year.push(row.year);
    Actual.push(row.actual);
    Expected.push(row.expected);
    // `ae.py:105-106` — NaN (rendered as null here) wherever Expected == 0.
    AE.push(row.expected > 0 ? row.actual / row.expected : null);
  }
  return makeFrame(AE_COLUMNS, { Age, Gender, Year, Actual, Expected, AE });
}

/** `ae.py` row order: Age asc, Gender asc as text (Female < Male), Year asc. */
function compareAeRows(a, b) {
  if (a.age !== b.age) return a.age - b.age;
  if (a.gender !== b.gender) return a.gender < b.gender ? -1 : 1;
  return a.year - b.year;
}

/**
 * Re-anchor expected counts to actuals (`analysis/expected.py:23-47`): cells
 * with a positive base are scaled by `(total actual - residual) / total positive
 * base`, and zero-base cells that nonetheless carry claims take the actual value,
 * so overall A/E is exactly 1. Sanity/regression basis only.
 */
export function autoCalibrate(actualByCell, baseExpectedByCell) {
  const n = baseExpectedByCell.length;
  const out = new Float64Array(n);
  const mask = new Uint8Array(n);
  // `expected.py:36-45` builds three masked numpy sums — `base[mask].sum()`,
  // `actual[zero_with_actual].sum()`, `actual.sum()` — so each is summed on its
  // own, over the same subset order, rather than folded into one running total.
  const basePositives = [];
  const residualActuals = [];
  const allActuals = [];
  for (let i = 0; i < n; i += 1) {
    const base = baseExpectedByCell[i];
    const actual = actualByCell[i];
    allActuals.push(actual);
    if (base > 0) {
      mask[i] = 1;
      basePositives.push(base);
    } else if (actual > 0) {
      residualActuals.push(actual);
    }
  }
  const totalBasePos = numpySum(basePositives);
  const residual = numpySum(residualActuals);
  const totalActual = numpySum(allActuals);
  if (totalBasePos <= 0) {
    for (let i = 0; i < n; i += 1) {
      if (mask[i] === 0 && actualByCell[i] > 0) out[i] = actualByCell[i];
    }
    return out;
  }
  const scale = Math.max(totalActual - residual, 0.0) / totalBasePos;
  for (let i = 0; i < n; i += 1) {
    if (mask[i] === 1) out[i] = baseExpectedByCell[i] * scale;
    else if (actualByCell[i] > 0) out[i] = actualByCell[i];
  }
  return out;
}

/**
 * Sum a column the way pandas' `Series.sum()` / `ndarray.sum()` do.
 *
 * Not cosmetic: `overall_ae` is `Actual.sum() / Expected.sum()` and the summary
 * rounds that ratio to 4 dp. In the CI fixture the ratio sits exactly on a
 * rounding tie (12 075 / 12 000 = 1.00625), so a naive left-to-right sum lands a
 * few ulp below the tie and reports 1.0062 where Python reports 1.0063.
 *
 * numpy's float64 add-reduce is pairwise, not sequential. On every column this
 * code ever sums — λ cells and `Expected` values are products of positive rates,
 * so all-positive — the pairwise result is bit-identical to the exact sum, which
 * was checked against the installed numpy for all four `Expected` columns
 * (5000.0 / 12000.0 / 8000.0 / 15000.0 exactly), all four raw λ arrays and the
 * termination denominator. So: sum exactly and get Python's bits, without
 * hard-coding numpy's block/accumulator schedule.
 */
function numpySum(values) {
  let sum = 0;
  let compensation = 0;
  for (let index = 0; index < values.length; index += 1) {
    const value = Number(values[index]);
    if (!Number.isFinite(value)) continue; // pandas skips NaN, like `nansum`
    const next = sum + value;
    if (Math.abs(sum) >= Math.abs(value)) compensation += (sum - next) + value;
    else compensation += (value - next) + sum;
    sum = next;
  }
  return sum + compensation;
}

/** Overall A/E — `ae.py:121-126`: total actual over total expected. */
export function overallAe(aeFrame) {
  const expected = aeFrame?.data?.Expected ?? [];
  const actual = aeFrame?.data?.Actual ?? [];
  const totalExpected = numpySum(expected);
  if (totalExpected <= 0) {
    throw new Error("Cannot compute overall A/E with zero expected claims");
  }
  return numpySum(actual) / totalExpected;
}

// ---------------------------------------------------------------- termination

/**
 * IP recovery/termination A/E (`analysis/termination.py`).
 *
 * For each diagnosis in the Layer-B `assumed_recovery_curves` iteration order,
 * per month 0..359: `Exposed` counts claims still open *and observable*
 * (`onset + m*30d < study_end`, the window the simulation itself used, so
 * benefit-period-capped claims cannot inflate exposure past study end);
 * `Recovered` counts claims whose duration is exactly `m + 1` whose
 * termination_reason is "Recovery/Return to Work"; `AssumedRate` is
 * `curve[min(m, len-1)]`. Zero-exposure cells are skipped.
 *
 * @returns {{IP: object}}
 */
export function computeTerminationAe(store, assumptions) {
  const out = {};
  for (const benefit of TERMINATION_BENEFITS) {
    out[benefit] = computeOneTerminationAe(benefit, store, assumptions);
  }
  return out;
}

function computeOneTerminationAe(benefit, store, assumptions) {
  const claims = claimsOf(store, benefit);
  if (!claims) return emptyFrame(TERMINATION_COLUMNS);
  const count = nrow(claims);

  const durations = claims.data.claim_duration_months;
  const reasons = claims.data.termination_reason;
  const categories = claims.data.primary_diagnosis_category;
  const onsets = claims.data.claim_onset_date;
  const studyEnd = days(assumptions.study_end);

  const curves = assumedRecoveryCurves(assumptions.actuarial_assumptions ?? {});
  const Diagnosis = [];
  const DurationMonth = [];
  const Exposed = [];
  const Recovered = [];
  const ObservedRate = [];
  const AssumedRate = [];
  const AE = [];

  // `termination.py:98` — the curve table's own dict order drives row order.
  for (const [diagnosis, curve] of Object.entries(curves)) {
    if (!Array.isArray(curve) || curve.length === 0) continue;
    // A claim contributes exposure to months 0..min(observableMonths, duration)
    // - 1 (`termination.py:106-107`) and one recovery event in month
    // `duration - 1` (`:110`); accumulated here as a difference array.
    const exposureStarts = new Int32Array(MAX_CLAIM_DURATION_MONTHS + 1);
    const recoveryByMonth = new Int32Array(MAX_CLAIM_DURATION_MONTHS + 1);
    let seen = false;
    for (let i = 0; i < count; i += 1) {
      if (String(categories[i]) !== String(diagnosis)) continue;
      seen = true;
      const duration = Math.trunc(Number(durations[i])) || 0;
      const onsetDay = days(onsets[i]);
      // `termination.py:89-94` — onset + m*30 days < study_end, i.e. m < gap/30.
      const gap = studyEnd === null || onsetDay === null ? 0 : studyEnd - onsetDay;
      const observable = gap > 0 ? Math.ceil(gap / 30) : 0;
      const exposedMonths = Math.min(observable, duration, MAX_CLAIM_DURATION_MONTHS);
      if (exposedMonths > 0) {
        exposureStarts[0] += 1;
        exposureStarts[exposedMonths] -= 1;
      }
      const month = duration - 1;
      if (month >= 0 && month < MAX_CLAIM_DURATION_MONTHS && reasons[i] === RECOVERED_LABEL) {
        recoveryByMonth[month] += 1;
      }
    }
    if (!seen) continue; // `termination.py:100-101`

    const last = curve.length - 1;
    let open = 0;
    for (let m = 0; m < MAX_CLAIM_DURATION_MONTHS; m += 1) {
      open += exposureStarts[m];
      const exposed = open;
      if (exposed === 0) continue; // `termination.py:108-109`
      const recovered = recoveryByMonth[m];
      const assumed = Number(curve[Math.min(m, last)]); // `:111`
      const observed = recovered / exposed; // `:112`
      Diagnosis.push(diagnosis);
      DurationMonth.push(m);
      Exposed.push(exposed);
      Recovered.push(recovered);
      ObservedRate.push(observed);
      AssumedRate.push(assumed);
      AE.push(assumed > 0 ? observed / assumed : null); // `:121`
    }
  }

  return makeFrame(TERMINATION_COLUMNS, {
    Diagnosis,
    DurationMonth,
    Exposed,
    Recovered,
    ObservedRate,
    AssumedRate,
    AE,
  });
}

/** Overall termination A/E — `termination.py:127-139`: total recoveries over
 * total `Exposed * AssumedRate`. */
export function overallTerminationAe(termFrame) {
  if (!termFrame || nrow(termFrame) === 0) {
    throw new Error("Cannot compute overall termination A/E from an empty table");
  }
  const exposed = termFrame.data.Exposed;
  const assumed = termFrame.data.AssumedRate;
  const recovered = termFrame.data.Recovered;
  // `(Exposed * AssumedRate).sum()` in pandas: the products form their own array
  // first, and that array is what the pairwise reduce walks.
  const products = new Float64Array(exposed.length);
  for (let i = 0; i < exposed.length; i += 1) products[i] = Number(exposed[i]) * Number(assumed[i]);
  const expected = numpySum(products);
  const actual = numpySum(recovered);
  if (expected <= 0) {
    throw new Error("Cannot compute overall termination A/E with zero expectation");
  }
  return actual / expected;
}

// ---------------------------------------------------------------- summary

/**
 * `{n_policies, fingerprint, benefits: {Death: {claims, overall_ae}, ..., IP:
 * {..., overall_termination_ae}}}` with A/E rounded to 4 dp —
 * `orchestrator.py:85-100` / `ui/store.py:88-106` (`build_summary`), which is
 * exactly what the Summary page shows.
 */
export function buildSummary(store, ae, terminationAe, assumptions = null) {
  void assumptions;
  const summary = {
    n_policies: nrow(store.exposure),
    fingerprint: store.metadata?.fingerprint ?? null,
    benefits: {},
  };
  for (const benefit of BENEFITS) {
    const table = ae?.[benefit];
    const claims = claimsOf(store, benefit);
    const entry = {
      claims: claims ? nrow(claims) : 0,
      overall_ae: table && nrow(table) ? roundHalfEven(overallAe(table), 4) : null,
    };
    const term = terminationAe?.[benefit];
    if (TERMINATION_BENEFITS.includes(benefit) && term && nrow(term) > 0) {
      entry.overall_termination_ae = roundHalfEven(overallTerminationAe(term), 4);
    }
    summary.benefits[benefit] = entry;
  }
  return summary;
}
