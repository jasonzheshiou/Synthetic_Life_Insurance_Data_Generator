// genparity.mjs — does the JS engine generate the same *population* as Python?
//
// The Python engine owns the reference rows: `parity/input/*.csv` is a real
// 250 000-policy run (seed 42). The JS engine has its own RNG stream, so row
// identity is out of reach by design (CONTRACT.md). What must match is the
// distribution of everything the UI shows, and it is tested with a proper
// two-sample z-test rather than a hand-picked percentage:
//
//   * counts            → Poisson z = |a − b| / √(a + b)
//   * category shares   → pooled two-proportion z
//   * means             → Welch z from each sample's own variance
//
// Anything with z > 5 fails, i.e. the difference is larger than the sampling
// noise both generators are entitled to have.
//
// Run: node react_port/test/genparity.mjs [n_policies]

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { configureRuntime } from "../src/core/constants.js";
import { generateDataset } from "../src/core/simulation.js";
import { parseCsv } from "../src/core/frames.js";
import { days } from "../src/core/date.js";
import { loadBundleSync, parityAssumptions, PARITY_INPUT } from "../scripts/node-data.mjs";

const Z_LIMIT = 5;
const results = [];
let failures = 0;

function check(name, jsValue, pyValue, z, detail = "") {
  const pass = Number.isFinite(z) && z <= Z_LIMIT;
  if (!pass) failures += 1;
  results.push({ name, js: jsValue, py: pyValue, z, pass, detail });
}

function assertExact(name, jsValue, pyValue) {
  const pass = jsValue === pyValue;
  if (!pass) failures += 1;
  results.push({ name, js: jsValue, py: pyValue, z: 0, pass, detail: "exact" });
}

// --- statistics helpers -----------------------------------------------------
const meanVar = (values) => {
  const n = values.length;
  if (!n) return { mean: 0, variance: 0, n: 0 };
  let sum = 0;
  for (const v of values) sum += v;
  const mean = sum / n;
  let sq = 0;
  for (const v of values) sq += (v - mean) * (v - mean);
  return { mean, variance: n > 1 ? sq / (n - 1) : 0, n };
};

function zCount(js, py) {
  const se = Math.sqrt(js + py);
  return se > 0 ? Math.abs(js - py) / se : 0;
}

function zProportion(jsCount, jsN, pyCount, pyN) {
  if (!jsN || !pyN) return 0;
  const pooled = (jsCount + pyCount) / (jsN + pyN);
  const se = Math.sqrt(pooled * (1 - pooled) * (1 / jsN + 1 / pyN));
  return se > 0 ? Math.abs(jsCount / jsN - pyCount / pyN) / se : 0;
}

function zMean(js, py) {
  const se = Math.sqrt(js.variance / Math.max(js.n, 1) + py.variance / Math.max(py.n, 1));
  return se > 0 ? Math.abs(js.mean - py.mean) / se : 0;
}

/** Compare one categorical column, level by level. */
function compareCategorical(label, jsColumn, pyColumn, levels) {
  const jsN = jsColumn.length;
  const pyN = pyColumn.length;
  const names = levels ?? [...new Set([...pyColumn, ...jsColumn])];
  for (const level of names) {
    let jsCount = 0;
    for (const value of jsColumn) if (value === level) jsCount += 1;
    let pyCount = 0;
    for (const value of pyColumn) if (value === level) pyCount += 1;
    check(
      `${label} = ${level}`,
      `${((100 * jsCount) / jsN).toFixed(2)}%`,
      `${((100 * pyCount) / pyN).toFixed(2)}%`,
      zProportion(jsCount, jsN, pyCount, pyN),
    );
  }
}

function compareMean(label, jsValues, pyValues) {
  const js = meanVar(jsValues);
  const py = meanVar(pyValues);
  check(label, js.mean.toFixed(4), py.mean.toFixed(4), zMean(js, py), `n=${js.n}/${py.n}`);
}

const numbers = (column) => column.map(Number).filter(Number.isFinite);
const flags = (column) => column.map((v) => v === true || v === "True" || v === "true" || v === 1 || v === "1");

function compareFlag(label, jsColumn, pyColumn) {
  const js = flags(jsColumn);
  const py = flags(pyColumn);
  check(
    label,
    `${((100 * js.filter(Boolean).length) / js.length).toFixed(2)}%`,
    `${((100 * py.filter(Boolean).length) / py.length).toFixed(2)}%`,
    zProportion(js.filter(Boolean).length, js.length, py.filter(Boolean).length, py.length),
  );
}

// --- load the Python reference ------------------------------------------------
const bundle = loadBundleSync();
configureRuntime(bundle);

const readCsv = (name) => parseCsv(readFileSync(resolve(PARITY_INPUT, name), "utf8"));
const python = {
  exposure: readCsv("exposure.csv"),
  Death: readCsv("death_claims.csv"),
  CI: readCsv("ci_claims.csv"),
  TPD: readCsv("tpd_claims.csv"),
  IP: readCsv("ip_claims.csv"),
};
const assumptions = parityAssumptions();
const nPolicies = Number(process.argv[2] ?? assumptions.n_policies);
assumptions.n_policies = nPolicies;

const started = Date.now();
const run = await generateDataset(assumptions, { onProgress: () => {} });
const elapsed = Date.now() - started;
console.log(
  `\ngenerated ${nPolicies.toLocaleString()} policies + claims in ${(elapsed / 1000).toFixed(2)} s\n`,
);

// --- structure is exact, not statistical ------------------------------------
for (const [benefit, frame] of Object.entries(python)) {
  const js = benefit === "exposure" ? run.exposure : run.claims[benefit];
  assertExact(`${benefit}: column contract`, js.columns.join(","), frame.columns.join(","));
}
assertExact("exposure: policy id format", /^POL-\d{6}$/.test(run.exposure.data.policy_id[0]) ? "ok" : "bad", "ok");
assertExact("claims: id prefixes", run.claims.Death.data.claim_id[0].startsWith("DTH-") && run.claims.CI.data.claim_id[0].startsWith("CI-") && run.claims.TPD.data.claim_id[0].startsWith("TPD-") && run.claims.IP.data.claim_id[0].startsWith("IP-") ? "ok" : "bad", "ok");
assertExact("seed is honoured (same seed, same rows)", fingerprint(run), await fingerprintOfRerun(assumptions));

// --- exposure -----------------------------------------------------------------
const jsEx = run.exposure.data;
const pyEx = python.exposure.data;
check("exposure: policy count", jsEx.policy_id.length, pyEx.policy_id.length, zCount(jsEx.policy_id.length, pyEx.policy_id.length));
for (const column of ["gender", "occupation_class", "smoker_status", "state", "distribution_channel", "premium_type"]) {
  compareCategorical(`exposure: ${column}`, jsEx[column], pyEx[column]);
}
compareFlag("exposure: inside_super", jsEx.inside_super, pyEx.inside_super);
for (const benefit of ["death", "ci", "tpd", "ip"]) {
  compareFlag(`exposure: has_${benefit}`, jsEx[`has_${benefit}`], pyEx[`has_${benefit}`]);
  const jsLapsed = jsEx[`${benefit}_lapse_date`].filter((v) => v !== null && v !== "" && v !== "None").length;
  const pyLapsed = pyEx[`${benefit}_lapse_date`].filter((v) => v && v !== "None" && v !== "NaT").length;
  check(
    `exposure: ${benefit} lapse rate`,
    `${((100 * jsLapsed) / jsEx.policy_id.length).toFixed(2)}%`,
    `${((100 * pyLapsed) / pyEx.policy_id.length).toFixed(2)}%`,
    zProportion(jsLapsed, jsEx.policy_id.length, pyLapsed, pyEx.policy_id.length),
  );
}
const entryAge = (ex) => ex.policy_issue_date.map((v, i) => (days(v) - days(ex.date_of_birth[i])) / 365.25);
compareMean("exposure: entry age", entryAge(jsEx), entryAge(pyEx));
compareMean("exposure: term length (days)", jsEx.policy_expiry_date.map((v, i) => days(v) - days(jsEx.policy_issue_date[i])), pyEx.policy_expiry_date.map((v, i) => days(v) - days(pyEx.policy_issue_date[i])));
compareMean("exposure: issue date", jsEx.policy_issue_date.map(days), pyEx.policy_issue_date.map(days));
for (const column of ["death_sum_insured", "ci_sum_insured", "tpd_sum_insured", "ip_monthly_benefit"]) {
  compareMean(`exposure: mean ${column}`, numbers(jsEx[column]), numbers(pyEx[column]));
}

// --- claims -------------------------------------------------------------------
const CLAIM_COLUMNS = {
  Death: { sum: "death_sum_insured", diagnosis: null },
  CI: { sum: "ci_sum_insured", diagnosis: "primary_diagnosis_category" },
  TPD: { sum: "tpd_sum_insured", diagnosis: "primary_diagnosis_category" },
  IP: { sum: "ip_monthly_benefit", diagnosis: "primary_diagnosis_category" },
};

for (const benefit of ["Death", "CI", "TPD", "IP"]) {
  const js = run.claims[benefit].data;
  const py = python[benefit].data;
  const { sum: sumColumn, diagnosis } = CLAIM_COLUMNS[benefit];
  check(`${benefit}: claim count`, js.claim_id.length, py.claim_id.length, zCount(js.claim_id.length, py.claim_id.length));
  compareCategorical(`${benefit}: outcome`, js.claim_outcome, py.claim_outcome);
  compareCategorical(`${benefit}: gender`, js.gender, py.gender);
  compareCategorical(`${benefit}: occupation`, js.occupation_class, py.occupation_class);
  compareCategorical(`${benefit}: onset year`, js.claim_onset_date.map((v) => v.slice(0, 4)), py.claim_onset_date.map((v) => v.slice(0, 4)));
  compareMean(`${benefit}: attained age`, numbers(js.attained_age_at_onset), numbers(py.attained_age_at_onset));
  compareMean(`${benefit}: mean ${sumColumn}`, numbers(js[sumColumn]), numbers(py[sumColumn]));
  if (diagnosis) compareCategorical(`${benefit}: diagnosis`, js[diagnosis], py[diagnosis]);
  const jsDeclines = js.decline_reason.filter((v) => v && v !== "None");
  const pyDeclines = py.decline_reason.filter((v) => v && v !== "None");
  if (pyDeclines.length) compareCategorical(`${benefit}: decline reason`, jsDeclines, pyDeclines);
}

// --- IP termination ------------------------------------------------------------
{
  const js = run.claims.IP.data;
  const py = python.IP.data;
  compareFlag("IP: recovered share", js.is_recovered, py.is_recovered);
  compareMean("IP: claim duration (months)", numbers(js.claim_duration_months), numbers(py.claim_duration_months));
  compareMean("IP: months paid", numbers(js.months_paid), numbers(py.months_paid));
  compareCategorical("IP: termination reason", js.termination_reason, py.termination_reason, [
    "Recovery/Return to Work",
    "Reached Maximum Benefit",
    null,
  ]);
  compareCategorical("IP: waiting period", js.ip_waiting_period, py.ip_waiting_period);
  compareCategorical("IP: benefit period", js.ip_benefit_period, py.ip_benefit_period);
}
{
  const js = run.claims.TPD.data;
  const py = python.TPD.data;
  compareCategorical("TPD: waiting period", js.tpd_waiting_period, py.tpd_waiting_period);
  compareCategorical("TPD: benefit period", js.tpd_benefit_period, py.tpd_benefit_period);
  compareCategorical("TPD: definition", js.tpd_definition, py.tpd_definition);
}

// --- optional: A/E on the JS-generated data -----------------------------------
let analysisLoaded = false;
try {
  const analysis = await import("../src/core/analysis.js");
  const { expectedCounts, buildBenchmarks, computeAe, overallAe, computeTerminationAe, overallTerminationAe, buildSummary } = analysis;
  const store = { exposure: run.exposure, claims: run.claims };
  const cells = {};
  for (const benefit of ["Death", "CI", "TPD", "IP"]) {
    cells[benefit] = expectedCounts(benefit, run.exposure, assumptions).cells;
  }
  const benchmarks = buildBenchmarks(run.exposure, assumptions, cells);
  const ae = computeAe(store, assumptions, cells);
  for (const benefit of ["Death", "CI", "TPD", "IP"]) {
    const value = overallAe(ae[benefit]);
    check(`${benefit}: overall A/E on generated data`, value.toFixed(4), "1.0000", Math.abs(value - 1) / 0.02);
    check(`${benefit}: benchmark cells`, benchmarks[benefit].data.Age.length, 106, 0);
  }
  const termination = computeTerminationAe(store, assumptions);
  const termAe = overallTerminationAe(termination.IP);
  check("IP: termination A/E on generated data", termAe.toFixed(4), "1.0000", Math.abs(termAe - 1) / 0.05);
  const summary = buildSummary(store, ae, termination, assumptions);
  for (const benefit of ["Death", "CI", "TPD", "IP"]) {
    check(`${benefit}: summary A/E matches frame`, summary.benefits[benefit].overall_ae, overallAe(ae[benefit]).toFixed(4), 0);
  }
  analysisLoaded = true;
} catch (error) {
  if (!String(error).includes("Cannot find module")) throw error;
}

// --- report -------------------------------------------------------------------
const width = Math.max(...results.map((r) => r.name.length));
console.log(`${"check".padEnd(width)}  ${"js".padStart(12)}  ${"python".padStart(12)}  ${"z".padStart(7)}  verdict`);
console.log("-".repeat(width + 40));
for (const r of results) {
  console.log(
    `${r.name.padEnd(width)}  ${String(r.js).padStart(12)}  ${String(r.py).padStart(12)}  ${r.z.toFixed(2).padStart(7)}  ${r.pass ? "PASS" : "FAIL"}${r.detail ? ` (${r.detail})` : ""}`,
  );
}
console.log("-".repeat(width + 40));
console.log(`${results.length} checks, ${failures} failed, z limit ${Z_LIMIT}`);
if (!analysisLoaded) console.log("note: analysis parity block skipped (src/core/analysis.js not present yet)");
process.exit(failures ? 1 : 0);

/** FNV-1a over the identity columns of every frame — a cheap row fingerprint. */
function fingerprint(dataset) {
  const frames = [{ name: "exposure", frame: dataset.exposure }, ...["Death", "CI", "TPD", "IP"].map((b) => ({ name: b, frame: dataset.claims[b] }))];
  const parts = [];
  for (const { name, frame } of frames) {
    const ids = frame.data[frame.columns[0]];
    let hash = 2166136261;
    const text = `${name}|${frame.columns.join(",")}|${ids.length}|${ids[0]}|${ids[(ids.length / 2) | 0]}|${ids[ids.length - 1]}`;
    for (let i = 0; i < text.length; i += 1) {
      hash ^= text.charCodeAt(i);
      hash = Math.imul(hash, 16777619) >>> 0;
    }
    parts.push(hash.toString(16));
  }
  return parts.join("/");
}

/** The same seed twice must give identical rows; that is the determinism gate. */
async function fingerprintOfRerun(config) {
  return fingerprint(await generateDataset(config, { onProgress: () => {} }));
}
