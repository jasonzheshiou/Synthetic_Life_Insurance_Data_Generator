// simulation.js — exposure and claims generation, ported from
// `experience/simulation/{exposure,claims,grid,rates}.py` plus
// `experience/rates/lapse.py`.
//
// Draw order follows Python (demographics → policy dates → premium / super →
// lapse → benefit attachment → sums insured, then Death, CI, TPD, IP in enum
// order). The stream itself differs from numpy's, so a seed reproduces the
// distributions rather than the rows — see CONTRACT.md.
//
// Column-oriented throughout: a 250 000-policy run builds ~2.5 M policy-year
// cells per benefit without allocating one object per cell.

import { makeRng } from "./rng.js";
import { makeFrame } from "./frames.js";
import { BENEFITS, benefitKey, constants } from "./constants.js";
import { days, daysFromCivil, isoFromDays, year as isoYear } from "./date.js";
import { simulateLapse } from "./lapse.js";
import {
  diagnosisMix,
  genderFactor,
  layerA,
  occupationClasses,
  occupationMultiplier,
  rateLadder,
  recoveryCurves,
  specificDiagnoses,
} from "./incidence.js";
import {
  assertPositiveMultiplier,
  buildNoiseFactors,
  multiplierByYear,
  recoveryMultiplier,
  studyYears,
} from "./controls.js";

const MONTH_DAYS = 30; // claim months are 30 days in the Python engine
const OPEN_MONTH_DAYS = 30.44; // …except the still-open tail
const PERSON_YEAR_DAYS = 365.25;
const POLICY_YEAR_DAYS = 365;
const CLAIM_ID_PREFIX = { Death: "DTH", CI: "CI", TPD: "TPD", IP: "IP" };

const pad6 = (n) => String(n).padStart(6, "0");
const clamp = (value, lo, hi) => (value < lo ? lo : value > hi ? hi : value);
const yieldToUi = () => new Promise((resolve) => setTimeout(resolve, 0));

export const EXPOSURE_COLUMNS = [
  "policy_id",
  "date_of_birth",
  "gender",
  "occupation_class",
  "smoker_status",
  "state",
  "distribution_channel",
  "death_sum_insured",
  "ci_sum_insured",
  "tpd_sum_insured",
  "ip_monthly_benefit",
  "has_death",
  "has_ci",
  "has_tpd",
  "has_ip",
  "policy_issue_date",
  "policy_expiry_date",
  "premium_type",
  "inside_super",
  "death_lapse_date",
  "ci_lapse_date",
  "tpd_lapse_date",
  "ip_lapse_date",
];

function weightedEntries(weightMap) {
  const entries = Object.entries(weightMap);
  return { names: entries.map(([name]) => name), weights: entries.map(([, weight]) => Number(weight)) };
}

/** `rng.choice(names, size=n, p=weights)` elementwise. */
function drawCategorical(rng, names, weights, n) {
  const out = new Array(n);
  for (let i = 0; i < n; i += 1) out[i] = names[rng.weighted(weights)];
  return out;
}

/** Binary search on a cumulative distribution: first index with cum[i] > target. */
function sampleCumulative(cumulative, u) {
  const target = u * cumulative[cumulative.length - 1];
  let lo = 0;
  let hi = cumulative.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (cumulative[mid] > target) hi = mid;
    else lo = mid + 1;
  }
  return lo;
}

/** `np.searchsorted(cumsum, u, side='left')`: first index with cum[i] >= u. */
function searchSortedLeft(cumulative, u) {
  let lo = 0;
  let hi = cumulative.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (cumulative[mid] < u) lo = mid + 1;
    else hi = mid;
  }
  return Math.min(lo, cumulative.length - 1);
}

/** Benefit-level in-force end: min(policy expiry, benefit lapse date). */
export function benefitExpiryDays(columns, benefit) {
  const lapseColumn = columns[`${benefitKey(benefit)}_lapse_date`];
  const n = columns.policy_id.length;
  const out = new Int32Array(n);
  for (let i = 0; i < n; i += 1) {
    const expiry = days(columns.policy_expiry_date[i]);
    const lapse = lapseColumn ? lapseColumn[i] : null;
    out[i] = lapse ? Math.min(expiry, days(lapse)) : expiry;
  }
  return out;
}

/**
 * The (policy × study-year) in-force cells for one benefit with each cell's base
 * expected count — `simulation/rates.base_cell_expectations`, enumerated
 * policy-major / year-minor exactly like `np.where(eligible)`.
 *
 * λ(cell) = rate_per_1000(age at year start)/1000 × gender factor
 *          × occupation multiplier × in-force days / 365.25
 */
export function baseCellExpectations(benefit, exposure, assumptions, layer) {
  const columns = exposure.data;
  const n = columns.policy_id.length;
  const years = studyYears(assumptions);
  const yearStarts = years.map((y) => daysFromCivil(y, 1, 1));
  const yearEnds = years.map((y) => daysFromCivil(y, 12, 31));
  const hasBenefit = columns[`has_${benefitKey(benefit)}`];
  const expiry = benefitExpiryDays(columns, benefit);
  const issue = new Int32Array(n);
  const dob = new Int32Array(n);
  for (let i = 0; i < n; i += 1) {
    issue[i] = days(columns.policy_issue_date[i]);
    dob[i] = days(columns.date_of_birth[i]);
  }
  const ladder = rateLadder(layer, benefit);
  const lastAge = ladder.length - 1;
  const genderCache = new Map();
  const occupationCache = new Map();

  const cellPolicy = [];
  const cellYear = [];
  const cellAge = [];
  const cellOverlap = [];
  const cellLambda = [];

  for (let i = 0; i < n; i += 1) {
    if (hasBenefit && !hasBenefit[i]) continue;
    const issueDay = issue[i];
    const expiryDay = expiry[i];
    if (expiryDay < yearStarts[0] || issueDay > yearEnds[yearEnds.length - 1]) continue;
    const birthDay = dob[i];
    let multiplier = genderCache.get(columns.gender[i]);
    if (multiplier === undefined) {
      multiplier = genderFactor(layer, benefit, columns.gender[i]);
      genderCache.set(columns.gender[i], multiplier);
    }
    let occupationMult = occupationCache.get(columns.occupation_class[i]);
    if (occupationMult === undefined) {
      occupationMult = occupationMultiplier(layer, benefit, columns.occupation_class[i]);
      occupationCache.set(columns.occupation_class[i], occupationMult);
    }
    multiplier *= occupationMult;
    for (let j = 0; j < years.length; j += 1) {
      const start = Math.max(issueDay, yearStarts[j]);
      const end = Math.min(expiryDay, yearEnds[j]);
      const inForceDays = end - start + 1; // inclusive, like Python
      if (inForceDays <= 0) continue;
      const age = Math.floor((yearStarts[j] - birthDay) / POLICY_YEAR_DAYS);
      cellPolicy.push(i);
      cellYear.push(j);
      cellAge.push(age);
      cellOverlap.push(inForceDays);
      cellLambda.push(ladder[clamp(age, 0, lastAge)] * multiplier * (inForceDays / PERSON_YEAR_DAYS));
    }
  }

  return {
    benefit,
    years,
    yearStarts,
    yearEnds,
    issue,
    expiry,
    dob,
    policy: Int32Array.from(cellPolicy),
    year: Int32Array.from(cellYear),
    ageAtYear: Int32Array.from(cellAge),
    overlapDays: Float64Array.from(cellOverlap),
    lambda: Float64Array.from(cellLambda),
  };
}

/**
 * Generate the unified exposure frame (one row per policy), mirroring
 * `simulation/exposure.py::generate_exposure`.
 */
export async function generateExposure(assumptions, rng, options = {}) {
  const onProgress = options.onProgress ?? (() => {});
  const cfg = constants();
  const n = Number(assumptions.n_policies);
  if (!Number.isFinite(n) || n <= 0) throw new Error(`n_policies must be > 0, got ${assumptions.n_policies}`);

  // --- demographics --------------------------------------------------------
  const genders = weightedEntries(cfg.genderWeights);
  const smokers = weightedEntries(cfg.smokerWeights);
  const states = weightedEntries(cfg.stateWeights);
  const channels = weightedEntries(cfg.channelWeights);
  const occupations = occupationClasses(assumptions.base_rates);

  const gender = drawCategorical(rng, genders.names, genders.weights, n);
  const occupationClass = drawCategorical(rng, occupations.names, occupations.weights, n);
  const smokerStatus = drawCategorical(rng, smokers.names, smokers.weights, n);
  const state = drawCategorical(rng, states.names, states.weights, n);
  const distributionChannel = drawCategorical(rng, channels.names, channels.weights, n);
  onProgress({ phase: "Exposure", done: 0.05 });
  await yieldToUi();

  // --- policy dates --------------------------------------------------------
  const epoch = days(cfg.issueEpoch);
  const studyEnd = days(assumptions.study_end);
  const endYear = isoYear(assumptions.study_end);
  const spanDays = studyEnd - epoch;

  const policyId = new Array(n);
  const issueDate = new Array(n);
  const expiryDate = new Array(n);
  const dateOfBirth = new Array(n);
  for (let i = 0; i < n; i += 1) {
    policyId[i] = `POL-${pad6(i + 1)}`;
    const issue = epoch + rng.randint(spanDays + 1);
    issueDate[i] = isoFromDays(issue);
    // Entry age 18 .. max(65 - years of study left, 18).
    const maxEntry = Math.max(65 - (endYear - isoYear(issueDate[i])), 18);
    const entryAge = 18 + rng.randint(maxEntry - 18 + 1);
    dateOfBirth[i] = isoFromDays(issue - Math.trunc(entryAge * PERSON_YEAR_DAYS));
    expiryDate[i] = isoFromDays(issue + 365 + rng.randint(18251 - 365 + 1));
  }
  onProgress({ phase: "Exposure", done: 0.15 });
  await yieldToUi();

  // --- premium type / super, then lapse (fixed draw order) ------------------
  const withLapse = assumptions.lapse !== null && assumptions.lapse !== undefined;
  const premiumType = new Array(n);
  const insideSuper = new Array(n);
  for (let i = 0; i < n; i += 1) {
    if (withLapse) {
      premiumType[i] = rng.next() < Number(cfg.premiumTypeSteppedProb) ? "Stepped" : "Level";
      insideSuper[i] = rng.next() < Number(cfg.insideSuperProb);
    } else {
      premiumType[i] = "Stepped";
      insideSuper[i] = false;
    }
  }

  let lapseDates = { Death: null, CI: null, TPD: null, IP: null };
  if (withLapse) {
    lapseDates = simulateLapse(
      {
        policy_issue_date: issueDate,
        policy_expiry_date: expiryDate,
        date_of_birth: dateOfBirth,
        gender,
        occupation_class: occupationClass,
        smoker_status: smokerStatus,
        distribution_channel: distributionChannel,
        premium_type: premiumType,
        inside_super: insideSuper,
      },
      assumptions,
      rng,
    );
  }
  onProgress({ phase: "Lapse", done: 0.35 });
  await yieldToUi();

  // --- benefit attachment ---------------------------------------------------
  const hasFlag = {};
  for (const benefit of BENEFITS) {
    const key = benefitKey(benefit);
    const probability = Number(cfg.benefitAttachment[benefit]);
    const column = new Array(n);
    for (let i = 0; i < n; i += 1) column[i] = rng.next() < probability;
    hasFlag[key] = column;
    // A benefit the policy does not carry cannot lapse.
    const dates = lapseDates[benefit] || new Array(n).fill(null);
    for (let i = 0; i < n; i += 1) if (!column[i]) dates[i] = null;
    lapseDates[benefit] = dates;
  }
  onProgress({ phase: "Sums insured", done: 0.45 });
  await yieldToUi();

  // --- sums insured ---------------------------------------------------------
  const whiteCollar = new Set(["Professional", "White Collar"]);
  const sumInsured = {};
  for (const benefit of ["Death", "CI", "TPD"]) {
    const paramsWhiteCollar = cfg.sumInsuredParamsWhiteCollar[benefit];
    const paramsOther = cfg.sumInsuredParams[benefit];
    const column = new Array(n);
    // Python draws the white-collar group first, then the rest; group order only
    // shifts the stream, not the distribution.
    for (const useWhiteCollar of [true, false]) {
      const params = useWhiteCollar ? paramsWhiteCollar : paramsOther;
      const mu = Number(params.mu);
      const sigma = Number(params.sigma);
      const lo = Number(params.lo);
      const hi = Number(params.hi);
      for (let i = 0; i < n; i += 1) {
        if (whiteCollar.has(occupationClass[i]) !== useWhiteCollar) continue;
        column[i] = clamp(rng.lognormal(mu, sigma), lo, hi);
      }
    }
    sumInsured[benefit] = column;
  }

  const incomeMu = Number(cfg.ipIncomeLognormal[0]);
  const incomeSigma = Number(cfg.ipIncomeLognormal[1]);
  const incomeLo = Number(cfg.ipIncomeBounds[0]);
  const incomeHi = Number(cfg.ipIncomeBounds[1]);
  const ipFactor = Number(cfg.ipBenefitFactor);
  const ipMonthlyBenefit = new Array(n);
  for (let i = 0; i < n; i += 1) {
    const income = clamp(rng.lognormal(incomeMu, incomeSigma), incomeLo, incomeHi);
    ipMonthlyBenefit[i] = Math.trunc(income * ipFactor);
  }
  onProgress({ phase: "Exposure", done: 0.55 });

  return makeFrame(EXPOSURE_COLUMNS, {
    policy_id: policyId,
    date_of_birth: dateOfBirth,
    gender,
    occupation_class: occupationClass,
    smoker_status: smokerStatus,
    state,
    distribution_channel: distributionChannel,
    death_sum_insured: pick(sumInsured.Death, identity(n), hasFlag.death, 0),
    ci_sum_insured: pick(sumInsured.CI, identity(n), hasFlag.ci, 0),
    tpd_sum_insured: pick(sumInsured.TPD, identity(n), hasFlag.tpd, 0),
    ip_monthly_benefit: pick(ipMonthlyBenefit, identity(n), hasFlag.ip, 0),
    has_death: hasFlag.death,
    has_ci: hasFlag.ci,
    has_tpd: hasFlag.tpd,
    has_ip: hasFlag.ip,
    policy_issue_date: issueDate,
    policy_expiry_date: expiryDate,
    premium_type: premiumType,
    inside_super: insideSuper,
    death_lapse_date: lapseDates.Death,
    ci_lapse_date: lapseDates.CI,
    tpd_lapse_date: lapseDates.TPD,
    ip_lapse_date: lapseDates.IP,
  });
}

const identity = (n) => {
  const out = new Int32Array(n);
  for (let i = 0; i < n; i += 1) out[i] = i;
  return out;
};

/** Slice `values` by `indexes`, zeroing rows where `flag` is false. */
function pick(values, indexes, flag, zero = 0) {
  const out = new Array(indexes.length);
  for (let k = 0; k < indexes.length; k += 1) {
    if (flag && !flag[indexes[k]]) {
      out[k] = zero;
      continue;
    }
    out[k] = values[indexes[k]];
  }
  return out;
}

/**
 * Month-by-month IP recovery (`claims.py::_apply_termination`): per claim-month
 * a recovery is drawn from the diagnosis curve scaled by the `ip_recovery`
 * control; claims still running at the 360-month cap take "Reached Maximum
 * Benefit", and claims open at study end keep their elapsed duration.
 */
function applyTermination(onsetDate, diagnosisCategory, assumptions, rng) {
  const cfg = constants();
  const curves = recoveryCurves(assumptions.base_rates);
  const studyEnd = days(assumptions.study_end);
  const maxMonths = Number(cfg.maxClaimDurationMonths);
  const recoveredLabel = "Recovery/Return to Work";
  const maxBenefitLabel = cfg.terminationReasonsIp.find((reason) => reason.includes("Maximum")) ?? null;

  const count = onsetDate.length;
  const isRecovered = new Array(count).fill(false);
  const recoveryDate = new Array(count).fill(null);
  const terminationReason = new Array(count).fill(null);
  const durations = new Array(count).fill(0);

  for (let k = 0; k < count; k += 1) {
    const onset = days(onsetDate[k]);
    const curve = curves[diagnosisCategory[k]];
    const rates = curve && curve.length ? curve : [0];
    const multiplier = recoveryMultiplier(assumptions.ip_recovery, diagnosisCategory[k], onsetDate[k]);
    let terminated = false;
    for (let m = 0; m < maxMonths; m += 1) {
      if (onset + m * MONTH_DAYS >= studyEnd) break;
      const rate = clamp(Number(rates[Math.min(m, rates.length - 1)]) * multiplier, 0, 1);
      if (rng.next() < rate) {
        durations[k] = m + 1;
        terminationReason[k] = recoveredLabel;
        isRecovered[k] = true;
        recoveryDate[k] = isoFromDays(onset + (m + 1) * MONTH_DAYS);
        terminated = true;
        break;
      }
    }
    if (terminated) continue;
    if (onset + (maxMonths - 1) * MONTH_DAYS >= studyEnd) {
      durations[k] = maxMonths;
      terminationReason[k] = maxBenefitLabel;
      continue;
    }
    durations[k] = clamp(Math.trunc((studyEnd - onset) / OPEN_MONTH_DAYS), 1, maxMonths);
  }

  return {
    is_recovered: isRecovered,
    recovery_date: recoveryDate,
    termination_reason: terminationReason,
    claim_duration_months: durations.map((value) => Number(value)),
    months_paid: durations.map((value) => Math.trunc(value)),
  };
}

/**
 * Generate one benefit's claims (`simulation/claims.py::generate_claims`):
 * Poisson(total) claims are placed on policy-year cells with probability
 * proportional to base λ × the control multiplier, then attributes are filled
 * in Python's order.
 */
export function generateClaims(benefit, exposure, assumptions, rng) {
  const cfg = constants();
  const columns = exposure.data;
  const target = Number(assumptions.targets[benefit]);
  if (!(target > 0)) return emptyClaims(benefit);

  const cells = baseCellExpectations(benefit, exposure, assumptions, layerA(assumptions));
  if (!cells.lambda.length) throw new Error(`No eligible exposure for ${benefit}`);

  // Drift/shock multiplier (evaluated at the year midpoint) × per-year noise.
  const noise = buildNoiseFactors(assumptions, cells.years, rng, BENEFITS);
  const multipliers = multiplierByYear(assumptions, benefit, cells.years, noise[benefit]);
  assertPositiveMultiplier(multipliers, benefit);

  const cellCount = cells.lambda.length;
  const cumulative = new Float64Array(cellCount);
  let total = 0;
  for (let c = 0; c < cellCount; c += 1) total += cells.lambda[c] * multipliers[cells.year[c]];
  if (!(total > 0) || !Number.isFinite(total)) throw new Error(`Degenerate claim weights for ${benefit}`);
  let running = 0;
  for (let c = 0; c < cellCount; c += 1) {
    running += (cells.lambda[c] * multipliers[cells.year[c]]) / total;
    cumulative[c] = running;
  }

  // The Poisson total is where the baseline A/E ≈ 1 sampling noise lives.
  const claimCount = Math.max(0, rng.poisson(target));
  const selected = new Int32Array(claimCount);
  const claimId = new Array(claimCount);
  const policyId = new Array(claimCount);
  const onsetDate = new Array(claimCount);
  const attainedAge = new Array(claimCount);
  const gender = new Array(claimCount);
  const occupationClass = new Array(claimCount);
  const outcome = new Array(claimCount);

  const outcomeSpec = Object.entries(cfg.claimOutcomes[benefit]);
  const outcomeNames = outcomeSpec.map(([name]) => name);
  const outcomeCumulative = [];
  let acc = 0;
  for (const [, probability] of outcomeSpec) {
    acc += Number(probability);
    outcomeCumulative.push(acc);
  }

  for (let k = 0; k < claimCount; k += 1) {
    const cell = sampleCumulative(cumulative, rng.next());
    const policy = cells.policy[cell];
    const yearIndex = cells.year[cell];
    selected[k] = policy;
    claimId[k] = `${CLAIM_ID_PREFIX[benefit]}-${pad6(k + 1)}`;
    policyId[k] = columns.policy_id[policy];
    const windowStart = Math.max(cells.issue[policy], cells.yearStarts[yearIndex]);
    const windowEnd = Math.min(cells.expiry[policy], cells.yearEnds[yearIndex]);
    const onset = windowStart + Math.trunc(rng.next() * (windowEnd - windowStart + 1));
    onsetDate[k] = isoFromDays(onset);
    attainedAge[k] = Math.floor((onset - cells.dob[policy]) / POLICY_YEAR_DAYS);
    gender[k] = columns.gender[policy];
    occupationClass[k] = columns.occupation_class[policy];
    outcome[k] = outcomeNames[searchSortedLeft(outcomeCumulative, rng.next())];
  }

  const declinePool =
    benefit === "Death" || benefit === "CI" ? cfg.declineReasonsDeathCi : cfg.declineReasonsTpdIp;
  const declineReason = new Array(claimCount).fill(null);
  const drawDeclines = () => {
    for (let k = 0; k < claimCount; k += 1) {
      if (outcome[k] === "Declined") declineReason[k] = declinePool[rng.randint(declinePool.length)];
    }
  };

  const frame = makeFrame(
    ["claim_id", "policy_id", "claim_onset_date", "attained_age_at_onset", "gender", "occupation_class", "claim_outcome"],
    {
      claim_id: claimId,
      policy_id: policyId,
      claim_onset_date: onsetDate,
      attained_age_at_onset: attainedAge,
      gender,
      occupation_class: occupationClass,
      claim_outcome: outcome,
    },
  );

  if (benefit === "Death") {
    drawDeclines();
    addColumns(frame, {
      death_sum_insured: pick(columns.death_sum_insured, selected),
      decline_reason: declineReason,
    });
    return frame;
  }

  // CI / TPD / IP: diagnoses first, then decline reasons (Python's draw order).
  const mix = diagnosisMix(assumptions.base_rates, benefit);
  const categories = mix.categories.length ? mix.categories : ["Other"];
  const weights = mix.categories.length ? mix.weights : [1];
  const diagnosisCategory = new Array(claimCount);
  const specificDiagnosis = new Array(claimCount);
  for (let k = 0; k < claimCount; k += 1) {
    const category = categories[rng.weighted(weights)];
    diagnosisCategory[k] = category;
    const options = specificDiagnoses(assumptions.base_rates, category);
    specificDiagnosis[k] = options.length ? options[rng.randint(options.length)] : category;
  }
  drawDeclines();

  if (benefit === "CI") {
    addColumns(frame, {
      ci_sum_insured: pick(columns.ci_sum_insured, selected),
      primary_diagnosis_category: diagnosisCategory,
      specific_diagnosis: specificDiagnosis,
      decline_reason: declineReason,
    });
    return frame;
  }

  if (benefit === "TPD") {
    const waiting = new Array(claimCount);
    const benefitPeriod = new Array(claimCount);
    const definition = new Array(claimCount);
    for (let k = 0; k < claimCount; k += 1) {
      waiting[k] = cfg.waitingPeriodsTpd[rng.randint(cfg.waitingPeriodsTpd.length)];
      benefitPeriod[k] = cfg.benefitPeriodsTpd[rng.randint(cfg.benefitPeriodsTpd.length)];
      definition[k] = cfg.tpdDefinitions[rng.randint(cfg.tpdDefinitions.length)];
    }
    addColumns(frame, {
      tpd_sum_insured: pick(columns.tpd_sum_insured, selected),
      primary_diagnosis_category: diagnosisCategory,
      specific_diagnosis: specificDiagnosis,
      decline_reason: declineReason,
      tpd_waiting_period: waiting,
      tpd_benefit_period: benefitPeriod,
      tpd_definition: definition,
    });
    return frame;
  }

  const waiting = new Array(claimCount);
  const benefitPeriod = new Array(claimCount);
  for (let k = 0; k < claimCount; k += 1) {
    waiting[k] = cfg.waitingPeriodsIp[rng.randint(cfg.waitingPeriodsIp.length)];
    benefitPeriod[k] = cfg.benefitPeriodsIp[rng.randint(cfg.benefitPeriodsIp.length)];
  }
  const termination = applyTermination(onsetDate, diagnosisCategory, assumptions, rng);
  addColumns(frame, {
    ip_monthly_benefit: pick(columns.ip_monthly_benefit, selected),
    primary_diagnosis_category: diagnosisCategory,
    specific_diagnosis: specificDiagnosis,
    decline_reason: declineReason,
    ip_waiting_period: waiting,
    ip_benefit_period: benefitPeriod,
    ...termination,
  });
  return frame;
}

function addColumns(frame, extra) {
  for (const [name, values] of Object.entries(extra)) {
    frame.columns.push(name);
    frame.data[name] = values;
  }
  return frame;
}

/** Zero-row frame with the benefit's column contract, for a target of 0. */
function emptyClaims(benefit) {
  const base = ["claim_id", "policy_id", "claim_onset_date", "attained_age_at_onset", "gender", "occupation_class", "claim_outcome"];
  const extras = {
    Death: ["death_sum_insured", "decline_reason"],
    CI: ["ci_sum_insured", "primary_diagnosis_category", "specific_diagnosis", "decline_reason"],
    TPD: [
      "tpd_sum_insured",
      "primary_diagnosis_category",
      "specific_diagnosis",
      "decline_reason",
      "tpd_waiting_period",
      "tpd_benefit_period",
      "tpd_definition",
    ],
    IP: [
      "ip_monthly_benefit",
      "primary_diagnosis_category",
      "specific_diagnosis",
      "decline_reason",
      "ip_waiting_period",
      "ip_benefit_period",
      "is_recovered",
      "recovery_date",
      "termination_reason",
      "claim_duration_months",
      "months_paid",
    ],
  };
  return emptyClaimsFrame([...base, ...(extras[benefit] ?? [])]);
}

function emptyClaimsFrame(columns) {
  return makeFrame(columns, Object.fromEntries(columns.map((column) => [column, []])));
}

/**
 * Exposure plus all four claim frames, one RNG stream, Python's order.
 * `onProgress({phase, done})` keeps the UI's progress bar honest.
 */
export async function generateDataset(assumptions, options = {}) {
  const onProgress = options.onProgress ?? (() => {});
  const rng = makeRng(Number(assumptions.seed) || 0);
  const exposure = await generateExposure(assumptions, rng, { onProgress });
  const claims = {};
  for (let i = 0; i < BENEFITS.length; i += 1) {
    const benefit = BENEFITS[i];
    onProgress({ phase: `Claims · ${benefit}`, done: 0.6 + 0.1 * i });
    await yieldToUi();
    claims[benefit] = generateClaims(benefit, exposure, assumptions, rng);
  }
  onProgress({ phase: "Claims", done: 1 });
  return { exposure, claims };
}
