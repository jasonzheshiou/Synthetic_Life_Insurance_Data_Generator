// constants.js — structural constants, injected from the Python engine.
//
// Everything here is *dumped* by `scripts/export_react_fixtures.py` into
// `sample/bundle.json` under `constants`, so the JS engine reads the same
// numbers the Python engine uses instead of a re-typed copy. Call
// `configureRuntime(bundle)` once at start-up (browser: after the embedded
// bundle is inflated; node: after reading the file).

let runtime = null;

export function configureRuntime(bundle) {
  runtime = { constants: bundle.constants, defaults: bundle.defaults, presets: bundle.presets };
  return runtime;
}

export function runtimeReady() {
  return runtime !== null;
}

/** The dumped `domain.constants` block (throws if start-up order is wrong). */
export function constants() {
  if (!runtime) throw new Error("configureRuntime(bundle) must run before using the engine");
  return runtime.constants;
}

/** Benefit keys in pipeline order (Death, CI, TPD, IP). */
export const BENEFITS = ["Death", "CI", "TPD", "IP"];

/** `Death -> "death"`: the lower-cased column stem used across the frames. */
export function benefitKey(benefit) {
  return benefit.toLowerCase();
}

export default constants;
