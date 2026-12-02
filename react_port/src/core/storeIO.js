// storeIO.js — the browser equivalent of `io/storage.py` and the assumption
// YAML files.
//
// Python writes a store as a directory of CSV/parquet files plus `metadata.json`;
// a web page has no directory, so the same content is offered two ways:
//   * a `.lie-store.json` file holding every frame (fast reload, no CSV re-parse), and
//   * the CSV/zip layout from `report.js` for interchange with the Python CLI.
// Assumptions move as YAML (the repo's own format, see `yaml.js`) or JSON.

import { makeFrame, parseCsv } from "./frames.js";
import { fromYaml } from "./yaml.js";
import { buildViews } from "./views.js";

const STORE_KIND = "lie-store";
const BENEFITS = ["Death", "CI", "TPD", "IP"];

/** Serialise the active dataset exactly as one reloadable file. */
export function storeToJson(views) {
  const frameOrNull = (frame) => (frame ? { columns: frame.columns, data: frame.data } : null);
  return JSON.stringify({
    kind: STORE_KIND,
    version: 1,
    generatedIn: "browser (React port)",
    assumptions: views.assumptions,
    summary: views.summary,
    exposure: frameOrNull(views.exposure),
    claims: Object.fromEntries(BENEFITS.map((b) => [b, frameOrNull(views.claims?.[b])])),
    benchmarks: Object.fromEntries(BENEFITS.map((b) => [b, frameOrNull(views.benchmarks?.[b])])),
    ae: Object.fromEntries(BENEFITS.map((b) => [b, frameOrNull(views.ae?.[b])])),
    terminationAe: Object.fromEntries(BENEFITS.map((b) => [b, frameOrNull(views.terminationAe?.[b])])),
  });
}

/** Rehydrate a file written by `storeToJson`, or recompute the analysis if absent. */
export function storeFromJson(text) {
  const parsed = JSON.parse(text);
  if (parsed.kind !== STORE_KIND) throw new Error("Not a Life Insurance Experience store file");
  const toFrame = (value) => (value ? makeFrame(value.columns, value.data) : null);
  return buildViews({
    assumptions: parsed.assumptions,
    exposure: toFrame(parsed.exposure),
    claims: Object.fromEntries(BENEFITS.map((b) => [b, toFrame(parsed.claims?.[b])]).filter(([, frame]) => frame)),
    benchmarks: parsed.benchmarks ? Object.fromEntries(BENEFITS.map((b) => [b, toFrame(parsed.benchmarks[b])]).filter(([, f]) => f)) : null,
    ae: parsed.ae ? Object.fromEntries(BENEFITS.map((b) => [b, toFrame(parsed.ae[b])]).filter(([, f]) => f)) : null,
    terminationAe: parsed.terminationAe
      ? Object.fromEntries(BENEFITS.map((b) => [b, toFrame(parsed.terminationAe[b])]).filter(([, f]) => f))
      : null,
    summary: parsed.summary ?? null,
    computeAnalysis: !parsed.ae,
  });
}

/**
 * Validate a loaded file before adopting it, mirroring how
 * `views_from_store(path)` validates a store directory before switching to it.
 */
export async function readStoreFile(file) {
  const text = await file.text();
  if (file.name.endsWith(".json") || text.trimStart().startsWith("{")) return storeFromJson(text);
  throw new Error("Unsupported store file — export a .json store from the app");
}

/** `load_assumptions(path)`: YAML (the repo format) or JSON. */
export async function readAssumptionsFile(file) {
  const text = await file.text();
  const name = file.name.toLowerCase();
  if (name.endsWith(".json")) return JSON.parse(text);
  const parsed = fromYaml(text);
  if (!parsed || typeof parsed !== "object") throw new Error("Could not read assumptions from this file");
  return parsed;
}

/**
 * Read CSV files back into frames (the `Data loading` page can take the same
 * CSVs the Python CLI writes). Column typing follows the frame helper: ISO dates
 * stay strings, `True/False` become booleans, numbers become numbers.
 */
export function frameFromCsvText(text) {
  return parseCsv(text);
}
