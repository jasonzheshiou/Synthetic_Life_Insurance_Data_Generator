// lapse.js — benefit-level premium lapse, ported from `experience/rates/lapse.py`.
//
// Same GLM-shaped annual hazard as Python: base rate by policy year and premium
// type, times age / gender / occupation-bucket / smoker / channel / super /
// premium multipliers (clipped to [0.5, 2.5] at policy level), times the
// benefit multiplier, clipped to [0.01, 0.50]. The lapse day is uniform inside
// the in-force slice of that policy year, after a 30-day cooling-off period.
//
// Python walks year-major over the whole population; this port walks
// policy-major, which is equivalent for the data and avoids 80 vector passes
// over 250 000 policies. Both consume one stream; neither makes the outcome
// depend on iteration order (each policy-year-benefit decision is local).

import { addDays, days, isoFromDays } from "./date.js";
import { constants } from "./constants.js";

/** `OCCUPATION_LAPSE_BUCKETS` lookup with Python's "4-5" fallback. */
function occupationBucket(buckets, occupationClass) {
  return buckets[occupationClass] ?? "4-5";
}

/**
 * `LapseModel.base_rate_for`: duration year 0-15 reads the table, beyond that
 * the floor applies.
 */
function baseRate(model, premiumType, durationYear) {
  const stepped = premiumType === "Stepped";
  const table = stepped ? model.base_rates_stepped : model.base_rates_level;
  if (durationYear <= 15) {
    const value = table[String(durationYear)] ?? table[durationYear];
    if (value !== undefined) return Number(value);
  }
  return Number(stepped ? model.floors.stepped : model.floors.level);
}

/**
 * The Python vectorised age-bucket lookup is buggy: `_AGE_BUCKET_EDGES` is
 * walked with `np.where(ages <= edge, label, labels)` and the last edge is
 * `(200, "66+")`, so *every* age ends up labelled "66+" (multiplier 1.10).
 * Reproduced deliberately — the committed A/E figures were generated with it.
 * `faithfulToPython = false` switches to the correct bucket helper.
 */
function ageMultiplier(model, age, faithfulToPython) {
  if (!faithfulToPython) return Number(model.age_mult[ageBucketLabel(model, age)]);
  const last = model.age_mult["66+"];
  return Number(last);
}

/** The correct scalar bucket helper (`lapse.age_bucket_label`), for reference. */
export function ageBucketLabel(model, age) {
  const edges = constants().lapse.ageBucketEdges;
  for (const [edge, label] of edges) if (age <= edge) return label;
  return "66+";
}

/**
 * Simulate lapse dates for a whole exposure.
 *
 * @param columns  exposure columns (issue/expiry/dob ISO strings, categories, flags)
 * @param assumptions  provides `lapse`, `study_start`, `study_end`
 * @param rng      the run's single stream
 * @param options  `{ faithfulAgeBucket = true }`
 * @returns `{ Death: (string|null)[], CI: […], TPD: […], IP: […] }` ISO lapse dates
 */
export function simulateLapse(columns, assumptions, rng, options = {}) {
  const faithfulAgeBucket = options.faithfulAgeBucket !== false;
  const model = assumptions.lapse;
  const benefits = ["Death", "CI", "TPD", "IP"];
  const out = { Death: [], CI: [], TPD: [], IP: [] };
  if (!model) {
    // `lapse: null` = the pre-lapse regression path: no draws, no lapse dates.
    return out;
  }

  const cfg = constants().lapse;
  const studyStart = days(assumptions.study_start);
  const studyEnd = days(assumptions.study_end);
  const n = columns.policy_issue_date.length;

  for (const benefit of benefits) out[benefit] = new Array(n).fill(null);

  for (let i = 0; i < n; i += 1) {
    const issue = days(columns.policy_issue_date[i]);
    const expiry = days(columns.policy_expiry_date[i]);
    const birth = days(columns.date_of_birth[i]);
    const effStart = Math.max(issue, studyStart);
    const effEnd = Math.min(expiry, studyEnd);
    const coolingEnd = effStart + cfg.coolingOffDays;
    if (!(effEnd > coolingEnd)) continue;

    const genderMult = Number(model.gender_mult[columns.gender[i]] ?? 1.0);
    const occBucket = occupationBucket(cfg.occupationBuckets, columns.occupation_class[i]);
    const occMult = Number(model.occupation_mult[occBucket] ?? 1.0);
    const smokerMult = Number(model.smoker_mult[columns.smoker_status[i]] ?? 1.0);
    const channelMult = Number(model.channel_mult[columns.distribution_channel[i]] ?? 1.0);
    const superMult = Number(columns.inside_super[i] ? model.super_mult.Yes : model.super_mult.No);
    const premiumMult = Number(model.premium_mult[columns.premium_type[i]] ?? 1.0);
    let policyMult = genderMult * occMult * smokerMult * channelMult * superMult * premiumMult;
    policyMult = Math.min(Math.max(policyMult, cfg.multMin), cfg.multMax);

    const premiumType = columns.premium_type[i];
    const maxYears = Math.min(Math.floor((effEnd - coolingEnd) / cfg.policyYearDays) + 1, cfg.maxSimulationYears);
    const active = { Death: true, CI: true, TPD: true, IP: true };

    for (let k = 1; k <= maxYears; k += 1) {
      const yearStart = effStart + (k - 1) * cfg.policyYearDays;
      const yearEnd = Math.min(effStart + k * cfg.policyYearDays, effEnd);
      const lo = Math.max(yearStart, coolingEnd);
      if (!(yearEnd > lo)) break; // this policy is out of force from here on
      const span = yearEnd - lo;
      const age = Math.floor((lo - birth) / cfg.policyYearDays);
      const ageMult = ageMultiplier(model, age, faithfulAgeBucket);
      const base = baseRate(model, premiumType, k - 1);

      for (const benefit of benefits) {
        if (!active[benefit]) continue;
        const rate = clamp(base * ageMult * policyMult * Number(model.benefit_mult[benefit]), cfg.rateMin, cfg.rateMax);
        if (rng.next() < rate) {
          const offset = Math.trunc(rng.next() * (span + 1));
          out[benefit][i] = isoFromDays(lo + offset);
          active[benefit] = false;
        }
      }
    }
  }
  return out;
}

function clamp(value, lo, hi) {
  return Math.min(Math.max(value, lo), hi);
}

/**
 * `lapse.effective_expiry`: benefit-level in-force end = min(policy expiry,
 * benefit lapse date); a blank lapse means the policy expiry stands.
 */
export function effectiveExpiry(columns, benefit) {
  const lapseColumn = columns[`${benefit.toLowerCase()}_lapse_date`];
  const n = columns.policy_expiry_date.length;
  const out = new Array(n);
  for (let i = 0; i < n; i += 1) {
    const expiry = columns.policy_expiry_date[i];
    const lapse = lapseColumn ? lapseColumn[i] : null;
    out[i] = lapse ? (lapse < expiry ? lapse : expiry) : expiry;
  }
  return out;
}
