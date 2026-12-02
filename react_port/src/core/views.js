// views.js — assembles the "active dataset" the pages read.
//
// `ui/store.py` has the same job in Python: `views_from_result` /
// `views_from_store` produce one object holding exposure, claims, benchmarks,
// A/E, termination A/E and the summary, and no page computes anything itself.
// Frames arriving from the embedded Python sample are already computed; a fresh
// browser run computes them here with the ported analysis engine.

import { nrow } from "./frames.js";
import {
  buildBenchmarks,
  buildSummary,
  computeAe,
  computeTerminationAe,
  expectedCounts,
  overallAe,
  overallTerminationAe,
} from "./analysis.js";
import { BENEFITS } from "./constants.js";

/**
 * @param {object} input
 * @param {object} input.assumptions   the assumptions this dataset belongs to
 * @param {object} input.exposure      exposure Frame
 * @param {object} input.claims        `{ Death, CI, TPD, IP }` Frames
 * @param {object} [input.benchmarks]  precomputed benchmark Frames
 * @param {object} [input.ae]          precomputed A/E Frames
 * @param {object} [input.terminationAe]
 * @param {object} [input.summary]
 * @param {boolean} [input.computeAnalysis] compute the analysis instead of reusing it
 * @returns the views object every page consumes
 */
export function buildViews(input) {
  const { assumptions, exposure, claims, computeAnalysis } = input;
  let { benchmarks, ae, terminationAe, summary } = input;

  if (computeAnalysis) {
    // One cell pass per benefit, shared by benchmarks and A/E (Python does the
    // same via `cellsByBenefit`, because it is the expensive part).
    const cells = {};
    for (const benefit of BENEFITS) cells[benefit] = expectedCounts(benefit, exposure, assumptions).cells;
    benchmarks = buildBenchmarks(exposure, assumptions, cells);
    const store = { exposure, claims };
    ae = computeAe(store, assumptions, cells);
    terminationAe = computeTerminationAe(store, assumptions);
    summary = buildSummary(store, ae, terminationAe, assumptions);
  }

  if (!summary) {
    summary = { n_policies: nrow(exposure), benefits: {} };
    for (const benefit of BENEFITS) {
      summary.benefits[benefit] = {
        claims: claims?.[benefit] ? nrow(claims[benefit]) : 0,
        overall_ae: ae?.[benefit] ? Number(overallAe(ae[benefit]).toFixed(4)) : null,
      };
      if (terminationAe?.[benefit]) {
        summary.benefits[benefit].overall_termination_ae = Number(overallTerminationAe(terminationAe[benefit]).toFixed(4));
      }
    }
  }

  return { assumptions, exposure, claims, benchmarks, ae, terminationAe, summary };
}

export { BENEFITS };
