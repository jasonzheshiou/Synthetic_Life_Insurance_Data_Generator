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

/** File published next to the page by `build.mjs` (gzipped, same-origin). */
export const FULL_STORE_FILE = "life-experience-store-250k.json.gz";

/**
 * Fetch the full-size store that ships beside the page and rehydrate it.
 * The page boots from the small embedded sample; this is the opt-in upgrade, so
 * one file stays ~2.5 MB while the 250,000-policy book (~10 MB gzipped) is only
 * transferred when somebody asks for it. `onProgress` gets bytes so far and the
 * declared total (0 when the server omits content-length).
 */
export async function fetchFullStore(url = FULL_STORE_FILE, onProgress) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`HTTP ${response.status} for ${url}`);
  const total = Number(response.headers.get("content-length") || 0);
  const chunks = [];
  let received = 0;
  if (response.body && typeof response.body.getReader === "function") {
    const reader = response.body.getReader();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
      received += value.length;
      onProgress?.({ phase: "download", received, total });
    }
  } else {
    const buffer = await response.arrayBuffer();
    chunks.push(new Uint8Array(buffer));
    received = buffer.byteLength;
    onProgress?.({ phase: "download", received, total });
  }
  onProgress?.({ phase: "inflate", received, total });
  const gzipped = new Blob(chunks);
  let text;
  if (typeof DecompressionStream === "function") {
    text = await new Response(gzipped.stream().pipeThrough(new DecompressionStream("gzip"))).text();
  } else {
    throw new Error("This browser cannot decompress the store (no DecompressionStream)");
  }
  onProgress?.({ phase: "parse", received, total });
  return storeFromJson(text);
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
