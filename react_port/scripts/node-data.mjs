// node-data.mjs — node-side bundle loader for tests and the build.
//
// The browser gets `sample/bundle.json` gzip-inlined into the HTML (see
// `build.mjs` and `src/core/data.js`); node just reads the plain JSON file, so
// the test harness never needs the DecompressionStream path.

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
export const REACT_PORT = resolve(here, "..");
export const ROOT = resolve(REACT_PORT, "..");
export const SAMPLE_BUNDLE = resolve(REACT_PORT, "sample/bundle.json");
export const PARITY_INPUT = resolve(REACT_PORT, "parity/input");
export const PARITY_ANALYSIS = resolve(REACT_PORT, "parity/analysis");

let cache = null;

/** Read (once) and return the fixture bundle: defaults, presets, constants, run. */
export function loadBundleSync() {
  if (!cache) cache = JSON.parse(readFileSync(SAMPLE_BUNDLE, "utf8"));
  return cache;
}

export function defaults() {
  return loadBundleSync().defaults;
}

export function presets() {
  return loadBundleSync().presets;
}

/** A copy of the dumped `Assumptions` the parity fixtures were generated from. */
export function parityAssumptions() {
  return JSON.parse(readFileSync(resolve(PARITY_INPUT, "assumptions.json"), "utf8"));
}
