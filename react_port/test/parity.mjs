// parity.mjs — deterministic parity of the ported analysis half.
//
// The Python engine owns the reference numbers: `parity/input/*.csv` is one real
// 20 000-policy dataset, `parity/analysis/*.csv` is what this repo's Python
// engine computes from exactly those frames. Nothing here is stochastic — same
// input frames must give the same output frames, so the bar is digit-for-digit:
// every cell is compared at 1e-9 relative (1e-12 absolute where the Python value
// is zero), and column order, row order and row counts must match too.
//
// Run: node react_port/test/parity.mjs
//
// Measured on this fixture: 20 000 policies × 10 study years in ~0.2 s
// (140 ms expected counts, ~50 ms everything else); the same analysis on
// 260 000 policies takes ~2.1 s.

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { makeFrame, nrow, parseCsv } from "../src/core/frames.js";
import {
  buildBenchmarks,
  buildSummary,
  computeAe,
  computeTerminationAe,
  expectedCounts,
  overallAe,
  overallTerminationAe,
  roundHalfEven,
} from "../src/core/analysis.js";
import {
  PARITY_ANALYSIS,
  PARITY_INPUT,
  parityAssumptions,
  presets,
} from "../scripts/node-data.mjs";

const REL = 1e-9;
const ABS_ZERO = 1e-12;
// All nine stored frames come back bit-identical (worst delta 0.0e+0). Two
// derived scalars stop at ~2e-16 instead: an overall A/E and the auto_calibrate
// scale both re-*sum* a column, and numpy's pairwise add-reduce differs from the
// exact sum by an ulp when that column does not happen to re-sum to a round
// number. The contract's tolerance is 1e-9; the observed deviation is 1e-16.

const results = [];
let failures = 0;

function report(name, detail, worst, pass) {
  if (!pass) failures += 1;
  results.push({ name, detail, worst, pass });
}

// ---------------------------------------------------------------- CSV loading

// Column types pinned for the fixtures, so a column whose first rows are all
// blank (the lapse dates) still lands as `null` and not as a guessed string.
const INPUT_TYPES = {
  date_of_birth: "date",
  policy_issue_date: "date",
  policy_expiry_date: "date",
  death_lapse_date: "date",
  ci_lapse_date: "date",
  tpd_lapse_date: "date",
  ip_lapse_date: "date",
  claim_onset_date: "date",
  recovery_date: "date",
  has_death: "bool",
  has_ci: "bool",
  has_tpd: "bool",
  has_ip: "bool",
  inside_super: "bool",
  is_recovered: "bool",
  attained_age_at_onset: "int",
  months_paid: "int",
};

// Python's own output frames: Age/Year/Actual/DurationMonth/Exposed/Recovered are
// integers, everything else a float or a string.
const OUTPUT_TYPES = {
  Age: "int",
  Year: "int",
  Actual: "int",
  DurationMonth: "int",
  Exposed: "int",
  Recovered: "int",
};

function readInput(name) {
  return parseCsv(readFileSync(resolve(PARITY_INPUT, `${name}.csv`), "utf8"), INPUT_TYPES);
}

function readOutput(name) {
  return parseCsv(readFileSync(resolve(PARITY_ANALYSIS, `${name}.csv`), "utf8"), OUTPUT_TYPES);
}

const isNumeric = (values) => {
  for (const value of values) {
    if (value === null) continue;
    if (typeof value !== "number") return false;
  }
  return true;
};

/** Relative delta; `ABS_ZERO` treats Python zeros as exact-ish. */
function cellDelta(js, py) {
  if (js === null || js === undefined) return py === null || py === undefined ? 0 : Infinity;
  if (py === null || py === undefined) return Infinity;
  if (typeof py === "string" || typeof js === "string") return js === py ? 0 : Infinity;
  if (py === 0) return Math.abs(js) <= ABS_ZERO ? 0 : Math.abs(js);
  return Math.abs(js - py) / Math.abs(py);
}

/** Compare one JS frame against the Python CSV, cell by cell. */
function compareFrame(label, jsFrame, pyFrame) {
  if (jsFrame.columns.join("|") !== pyFrame.columns.join("|")) {
    report(label, `column mismatch: ${jsFrame.columns.join(",")}`, Infinity, false);
    return;
  }
  const rows = nrow(pyFrame);
  if (nrow(jsFrame) !== rows) {
    report(label, `row count ${nrow(jsFrame)} vs ${rows}`, Infinity, false);
    return;
  }
  let worst = 0;
  let worstWhere = "";
  let badCells = 0;
  for (const column of pyFrame.columns) {
    const pyColumn = pyFrame.data[column];
    const jsColumn = jsFrame.data[column];
    const numeric = isNumeric(pyColumn);
    for (let i = 0; i < rows; i += 1) {
      const delta = numeric ? cellDelta(jsColumn[i], pyColumn[i]) : cellDelta(jsColumn[i], pyColumn[i]);
      if (delta > worst) {
        worst = delta;
        worstWhere = `${column}[${i}] js=${jsColumn[i]} py=${pyColumn[i]}`;
      }
      const tol = numeric ? REL : 0;
      if (delta > tol) badCells += 1;
    }
  }
  report(label, `${rows} rows × ${pyFrame.columns.length} cols; ${badCells} bad; ${worstWhere}`, worst, badCells === 0);
}

/** Compare a derived scalar (overall A/E, counts, …) at the same tolerance. */
function checkScalar(label, jsValue, pyValue, tolerance = REL) {
  const delta = cellDelta(jsValue, pyValue);
  report(label, `js=${jsValue} py=${pyValue}`, delta, delta <= tolerance);
}

// ---------------------------------------------------------------- fixtures

const assumptions = parityAssumptions();
const store = {
  exposure: readInput("exposure"),
  claims: {
    Death: readInput("death_claims"),
    CI: readInput("ci_claims"),
    TPD: readInput("tpd_claims"),
    IP: readInput("ip_claims"),
  },
  benchmarks: {},
  metadata: { fingerprint: JSON.parse(readFileSync(resolve(PARITY_ANALYSIS, "summary.json"), "utf8")).fingerprint },
};
const BENEFITS = ["Death", "CI", "TPD", "IP"];

// ---------------------------------------------------------------- main run
// One grid walk per benefit, shared by the benchmark tables and A/E — exactly
// what `orchestrator.py:60-83` does.

const t0 = performance.now();
const cells = {};
for (const benefit of BENEFITS) cells[benefit] = expectedCounts(benefit, store.exposure, assumptions).cells;
const tCells = performance.now() - t0;

const t1 = performance.now();
const benchmarks = buildBenchmarks(store.exposure, assumptions, cells);
const tBench = performance.now() - t1;

const t2 = performance.now();
const ae = computeAe(store, assumptions, cells);
const tAe = performance.now() - t2;

const t3 = performance.now();
const terminationAe = computeTerminationAe(store, assumptions);
const tTerm = performance.now() - t3;

const summary = buildSummary(store, ae, terminationAe, assumptions);
const tTotal = performance.now() - t0;

for (const benefit of BENEFITS) {
  compareFrame(`ae_${benefit}`, ae[benefit], readOutput(`ae_${benefit}`));
}
for (const benefit of BENEFITS) {
  compareFrame(`benchmark_${benefit}`, benchmarks[benefit], readOutput(`benchmark_${benefit}`));
}
compareFrame("termination_IP", terminationAe.IP, readOutput("termination_IP"));

// summary.json — the shape the Summary page shows.
const pySummary = JSON.parse(readFileSync(resolve(PARITY_ANALYSIS, "summary.json"), "utf8"));
report(
  "summary",
  JSON.stringify(summary.benefits),
  0,
  summary.n_policies === pySummary.n_policies &&
    summary.fingerprint === pySummary.fingerprint &&
    BENEFITS.every(
      (benefit) =>
        summary.benefits[benefit].claims === pySummary.benefits[benefit].claims &&
        summary.benefits[benefit].overall_ae === pySummary.benefits[benefit].overall_ae &&
        (pySummary.benefits[benefit].overall_termination_ae === undefined ||
          summary.benefits[benefit].overall_termination_ae ===
            pySummary.benefits[benefit].overall_termination_ae),
    ),
);

// ------------------------------------------------------- (a) auto_calibrate == 1
// `analysis/expected.py:23-47` re-anchors Expected onto Actual, so overall A/E
// must come out at 1 for every benefit.
{
  const auto = { ...assumptions, expected_basis: "auto_calibrate" };
  const autoAe = computeAe(store, auto, cells);
  for (const benefit of BENEFITS) {
    const value = overallAe(autoAe[benefit]);
    report(
      `auto_calibrate_${benefit}`,
      `overall A/E = ${value}`,
      Math.abs(value - 1),
      Math.abs(value - 1) < 1e-9,
    );
  }
}

// ------------------------------------------------------- (b) lapse disabled
// Two different "no lapse" situations:
//
//  (b1) `assumptions.lapse = null` turns the lapse *model* off. That is a
//       generation concern only — the analysis reads expiry dates out of the
//       exposure frame — so not one number may move.
//
//  (b2) a store written before the lapse model, i.e. with no `<benefit>_lapse_date`
//       columns at all. `rates/lapse.py:302-307` then returns the policy expiry
//       unchanged, and that really does change the exposure (these frames carry
//       3 995 Death lapse dates), so the reference is Python's own answer for
//       those frames, computed once:
//
//   .venv/bin/python - <<'PY'   # same CSV loader as checks (c) and (d)
//   # exp = parity/input/exposure.csv with dates + bools typed,
//   # bare = exp.drop(columns=[c for c in exp if c.endswith("_lapse_date")])
//   # overall_ae(compute_ae(store(bare),
//   #                        Assumptions.model_validate(assumptions.json))[b])
//   PY
const PY_NO_LAPSE_COLUMNS_AE = {
  Death: 1.0166,
  CI: 1.00625,
  TPD: 1.004875,
  IP: 0.9933333333333334,
};
{
  const noLapseAssumptions = { ...assumptions, lapse: null };
  const noLapseCells = {};
  for (const benefit of BENEFITS) {
    noLapseCells[benefit] = expectedCounts(benefit, store.exposure, noLapseAssumptions).cells;
  }
  const noLapseAe = computeAe(store, noLapseAssumptions, noLapseCells);
  for (const benefit of BENEFITS) {
    const delta = cellDelta(overallAe(noLapseAe[benefit]), overallAe(ae[benefit]));
    report(`lapse_null_${benefit}`, `overall A/E unchanged at ${overallAe(ae[benefit])}`, delta, delta === 0);
  }

  const lapseColumns = ["death", "ci", "tpd", "ip"].map((key) => `${key}_lapse_date`);
  const bareColumns = store.exposure.columns.filter((column) => !lapseColumns.includes(column));
  const bareData = {};
  for (const column of bareColumns) bareData[column] = store.exposure.data[column];
  const bareStore = { ...store, exposure: makeFrame(bareColumns, bareData) };
  const bareCells = {};
  for (const benefit of BENEFITS) bareCells[benefit] = expectedCounts(benefit, bareStore.exposure, assumptions).cells;
  const bareAe = computeAe(bareStore, assumptions, bareCells);
  for (const benefit of BENEFITS) {
    checkScalar(
      `no_lapse_columns_${benefit}`,
      overallAe(bareAe[benefit]),
      PY_NO_LAPSE_COLUMNS_AE[benefit],
    );
  }
}

// ------------------------------------------------------- (c) Layer B change moves A/E
// Ground truth, computed once with the project venv from these very frames:
//
//   .venv/bin/python - <<'PY'
//   # /tmp/gt_analysis.py — loads parity/input/*.csv, then
//   # sm = {**assumptions.json, "actuarial_assumptions":
//   #       bundle["presets"]["standard_mortality"]["actuarial_assumptions"]}
//   # compute_ae(store, Assumptions.model_validate(sm))["Death"] -> overall_ae()
//   # -> 68.41920750097825   (Layer B table 10% lighter AND calibrate_to_target off)
//   PY
const PY_DEATH_AE_STANDARD_MORTALITY = 68.41920750097825;
{
  const patched = {
    ...assumptions,
    actuarial_assumptions: presets().standard_mortality.actuarial_assumptions,
  };
  const patchedCells = { Death: expectedCounts("Death", store.exposure, patched).cells };
  const patchedAe = computeAe(store, patched, patchedCells);
  const value = overallAe(patchedAe.Death);
  const baseline = overallAe(ae.Death);
  const delta = cellDelta(value, PY_DEATH_AE_STANDARD_MORTALITY);
  report(
    "standard_mortality_Death_ae",
    `js=${value} py=${PY_DEATH_AE_STANDARD_MORTALITY} (baseline ${baseline})`,
    delta,
    delta <= 0.01 &&
      delta <= REL * Math.abs(PY_DEATH_AE_STANDARD_MORTALITY) &&
      value > 1 === PY_DEATH_AE_STANDARD_MORTALITY > 1,
  );
}

// ------------------------------------------------------- (d) banker's rounding
// Vector generated once with the project venv (exact binary ties at 4 dp,
// near-ties from both sides, small magnitudes, the textbook traps, mirrored to
// the negatives). Reproduce it with:
//
//   .venv/bin/python /tmp/gen_round_vector.py
//
// The interesting entries are e.g. 0.03125 -> 0.0312 (a real tie, rounded to
// even) and 0.00115 -> 0.0011 (the double is *below* the midpoint), which a
// "round the decimal text" implementation gets wrong in opposite directions.
const PYTHON_ROUND4 = [
  [0.03125,0.0312], [0.09375,0.0938], [0.15625,0.1562], [0.21875,0.2188],
  [0.28125,0.2812], [0.34375,0.3438], [0.40625,0.4062], [0.46875,0.4688],
  [0.53125,0.5312], [0.59375,0.5938], [0.65625,0.6562], [0.71875,0.7188],
  [0.78125,0.7812], [0.84375,0.8438], [0.90625,0.9062], [0.96875,0.9688],
  [1.03125,1.0312], [1.09375,1.0938], [1.15625,1.1562], [1.21875,1.2188],
  [1.28125,1.2812], [1.34375,1.3438], [1.40625,1.4062], [1.46875,1.4688],
  [1.53125,1.5312], [1.59375,1.5938], [1.65625,1.6562], [1.71875,1.7188],
  [1.78125,1.7812], [1.84375,1.8438], [1.90625,1.9062], [1.96875,1.9688],
  [2.03125,2.0312], [2.09375,2.0938], [2.15625,2.1562], [2.21875,2.2188],
  [2.28125,2.2812], [2.34375,2.3438], [2.40625,2.4062], [2.46875,2.4688],
  [0.000100000001,0.0001], [0.000200000001,0.0002], [0.00030000000099999997,0.0003], [0.000400000001,0.0004],
  [0.000500000001,0.0005], [0.0006000000009999999,0.0006], [0.000700000001,0.0007], [0.000800000001,0.0008],
  [0.000900000001,0.0009], [0.001000000001,0.001], [0.001100000001,0.0011], [0.0012000000009999999,0.0012],
  [0.001300000001,0.0013], [0.001400000001,0.0014], [0.001500000001,0.0015], [0.001600000001,0.0016],
  [0.001700000001,0.0017], [0.001800000001,0.0018], [0.001900000001,0.0019], [0.002000000001,0.002],
  [0.002100000001,0.0021], [0.002200000001,0.0022], [0.002300000001,0.0023], [0.002400000001,0.0024],
  [0.002500000001,0.0025], [0.002600000001,0.0026], [0.002700000001,0.0027], [0.002800000001,0.0028],
  [0.002900000001,0.0029], [0.003000000001,0.003], [9.999999900000001e-05,0.0001], [0.00019999999900000001,0.0002],
  [0.000299999999,0.0003], [0.000399999999,0.0004], [0.000499999999,0.0005], [0.000599999999,0.0006],
  [0.000699999999,0.0007], [0.000799999999,0.0008], [0.000899999999,0.0009], [0.000999999999,0.001],
  [0.001099999999,0.0011], [0.001199999999,0.0012], [0.001299999999,0.0013], [0.001399999999,0.0014],
  [0.001499999999,0.0015], [0.001599999999,0.0016], [0.001699999999,0.0017], [0.001799999999,0.0018],
  [0.001899999999,0.0019], [0.001999999999,0.002], [0.002099999999,0.0021], [0.002199999999,0.0022],
  [0.002299999999,0.0023], [0.002399999999,0.0024], [0.002499999999,0.0025], [0.002599999999,0.0026],
  [0.002699999999,0.0027], [0.002799999999,0.0028], [0.002899999999,0.0029], [0.002999999999,0.003],
  [1.00000005e-05,0.0], [2.0000000500000003e-05,0.0], [3.0000000500000002e-05,0.0], [4.00000005e-05,0.0],
  [5.00000005e-05,0.0001], [6.00000005e-05,0.0001], [7.000000049999999e-05,0.0001], [8.00000005e-05,0.0001],
  [9.00000005e-05,0.0001], [0.0001000000005,0.0001], [2.675,2.675], [0.0125,0.0125],
  [0.0375,0.0375], [8.835,8.835], [1.00625,1.0063], [0.000123456,0.0001],
  [0.3333333333333333,0.3333], [1e-09,0.0], [1e-13,0.0], [0.0,0.0],
  [1e+17,1e+17], [123456.78905,123456.7891], [0.00115,0.0011], [0.00125,0.0013],
  [0.00135,0.0014], [0.00145,0.0014], [0.00155,0.0015], [0.00165,0.0016],
  [0.00175,0.0018], [0.00185,0.0019], [-0.03125,-0.0312], [-0.09375,-0.0938],
  [-0.15625,-0.1562], [-0.21875,-0.2188], [-0.28125,-0.2812], [-0.34375,-0.3438],
  [-0.40625,-0.4062], [-0.46875,-0.4688], [-0.53125,-0.5312], [-0.59375,-0.5938],
  [-0.65625,-0.6562], [-0.71875,-0.7188], [-0.78125,-0.7812], [-0.84375,-0.8438],
  [-0.90625,-0.9062], [-0.96875,-0.9688], [-1.03125,-1.0312], [-1.09375,-1.0938],
  [-1.15625,-1.1562], [-1.21875,-1.2188], [-1.28125,-1.2812], [-1.34375,-1.3438],
  [-1.40625,-1.4062], [-1.46875,-1.4688], [-1.53125,-1.5312], [-1.59375,-1.5938],
  [-1.65625,-1.6562], [-1.71875,-1.7188], [-1.78125,-1.7812], [-1.84375,-1.8438],
  [-1.90625,-1.9062], [-1.96875,-1.9688], [-2.03125,-2.0312], [-2.09375,-2.0938],
  [-2.15625,-2.1562], [-2.21875,-2.2188], [-2.28125,-2.2812], [-2.34375,-2.3438],
  [-2.40625,-2.4062], [-2.46875,-2.4688], [-0.000100000001,-0.0001], [-0.000200000001,-0.0002],
  [-0.00030000000099999997,-0.0003], [-0.000400000001,-0.0004], [-0.000500000001,-0.0005], [-0.0006000000009999999,-0.0006],
  [-0.000700000001,-0.0007], [-0.000800000001,-0.0008], [-0.000900000001,-0.0009], [-0.001000000001,-0.001],
  [-0.001100000001,-0.0011], [-0.0012000000009999999,-0.0012], [-0.001300000001,-0.0013], [-0.001400000001,-0.0014],
  [-0.001500000001,-0.0015], [-0.001600000001,-0.0016], [-0.001700000001,-0.0017], [-0.001800000001,-0.0018],
  [-0.001900000001,-0.0019], [-0.002000000001,-0.002], [-0.002100000001,-0.0021], [-0.002200000001,-0.0022],
  [-0.002300000001,-0.0023], [-0.002400000001,-0.0024], [-0.002500000001,-0.0025], [-0.002600000001,-0.0026],
  [-0.002700000001,-0.0027], [-0.002800000001,-0.0028], [-0.002900000001,-0.0029], [-0.003000000001,-0.003],
  [-9.999999900000001e-05,-0.0001], [-0.00019999999900000001,-0.0002], [-0.000299999999,-0.0003], [-0.000399999999,-0.0004],
  [-0.000499999999,-0.0005], [-0.000599999999,-0.0006], [-0.000699999999,-0.0007], [-0.000799999999,-0.0008],
  [-0.000899999999,-0.0009], [-0.000999999999,-0.001], [-0.001099999999,-0.0011], [-0.001199999999,-0.0012],
  [-0.001299999999,-0.0013], [-0.001399999999,-0.0014], [-0.001499999999,-0.0015], [-0.001599999999,-0.0016],
  [-0.001699999999,-0.0017], [-0.001799999999,-0.0018], [-0.001899999999,-0.0019], [-0.001999999999,-0.002],
  [-0.002099999999,-0.0021], [-0.002199999999,-0.0022], [-0.002299999999,-0.0023], [-0.002399999999,-0.0024],
  [-0.002499999999,-0.0025], [-0.002599999999,-0.0026], [-0.002699999999,-0.0027], [-0.002799999999,-0.0028],
  [-0.002899999999,-0.0029], [-0.002999999999,-0.003], [-1.00000005e-05,-0.0], [-2.0000000500000003e-05,-0.0],
  [-3.0000000500000002e-05,-0.0], [-4.00000005e-05,-0.0], [-5.00000005e-05,-0.0001], [-6.00000005e-05,-0.0001],
  [-7.000000049999999e-05,-0.0001], [-8.00000005e-05,-0.0001], [-9.00000005e-05,-0.0001], [-0.0001000000005,-0.0001],
  [-2.675,-2.675], [-0.0125,-0.0125], [-0.0375,-0.0375], [-8.835,-8.835],
  [-1.00625,-1.0063], [-0.000123456,-0.0001], [-0.3333333333333333,-0.3333], [-1e-09,-0.0],
  [-1e-13,-0.0], [-1e+17,-1e+17], [-123456.78905,-123456.7891], [-0.00115,-0.0011],
  [-0.00125,-0.0013], [-0.00135,-0.0014], [-0.00145,-0.0014], [-0.00155,-0.0015],
  [-0.00165,-0.0016], [-0.00175,-0.0018], [-0.00185,-0.0019]
];
{
  let worst = 0;
  let bad = 0;
  let worstWhere = "";
  for (const [x, expected] of PYTHON_ROUND4) {
    const js = roundHalfEven(x, 4);
    const delta = cellDelta(js, expected);
    if (delta > worst) {
      worst = delta;
      worstWhere = `round(${x}, 4) js=${js} py=${expected}`;
    }
    if (js !== expected) bad += 1;
  }
  report(`roundHalfEven (${PYTHON_ROUND4.length} values)`, worstWhere || "exact on all", worst, bad === 0);
}

// Sanity: roundHalfEven is what the benchmark tables use, so prove the call site
// agrees with Python on one hand-picked cell too.
{
  const first = readOutput("benchmark_Death");
  const js = benchmarks.Death;
  const column = "DeathMortalityRatePer1000_2015";
  let worst = 0;
  for (let i = 0; i < nrow(first); i += 1) {
    worst = Math.max(worst, cellDelta(js.data[column][i], first.data[column][i]));
  }
  report("benchmark_Death 2015 column", `worst rel delta ${worst}`, worst, worst <= REL);
}

// ---------------------------------------------------------------- output

const width = Math.max(...results.map((r) => r.name.length));
console.log(`\n${"check".padEnd(width)}  ${"worst delta".padStart(12)}  status  detail`);
console.log("-".repeat(width + 60));
for (const r of results) {
  const worst = r.worst === Infinity ? "  mismatch" : r.worst.toExponential(2).padStart(12);
  console.log(
    `${r.name.padEnd(width)}  ${worst}  ${r.pass ? "PASS" : "FAIL"}  ${r.detail}`,
  );
}
console.log("-".repeat(width + 60));
console.log(
  `timings (${nrow(store.exposure).toLocaleString()} policies × ${
    assumptions.study_end.slice(0, 4) - assumptions.study_start.slice(0, 4) + 1
  } study years): expected ${tCells.toFixed(0)} ms · benchmarks ${tBench.toFixed(0)} ms` +
    ` · A/E ${tAe.toFixed(0)} ms · termination ${tTerm.toFixed(0)} ms · total ${tTotal.toFixed(0)} ms`,
);
console.log(`${results.length - failures}/${results.length} checks passed`);
process.exit(failures ? 1 : 0);
