// yaml.mjs — prove the YAML subset parser reproduces the real preset files.
//
// `assumptions/serialize.py` round-trips YAML through pydantic, so the Python
// dump is the ground truth for the browser's File I/O. Every preset in the repo
// is parsed by `fromYaml` and compared against the JSON dump the fixture
// exporter produced, field by field.

import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { fromYaml, toYaml } from "../src/core/yaml.js";
import { loadBundleSync, ROOT } from "../scripts/node-data.mjs";

const bundle = loadBundleSync();
const presetDir = resolve(ROOT, "presets");
const files = readdirSync(presetDir).filter((name) => name.endsWith(".yaml"));
let failures = 0;

/** Deep compare that ignores key order and reports the first diverging path. */
function diff(a, b, path = "$") {
  if (a === null || b === null || typeof a !== typeof b) return `${path}: js=${JSON.stringify(a)} py=${JSON.stringify(b)}`;
  if (Array.isArray(a) !== Array.isArray(b)) return `${path}: shape`;
  if (typeof a !== "object") {
    if (typeof a === "number" && Math.abs(a - b) < 1e-12) return null;
    return a === b ? null : `${path}: js=${JSON.stringify(a)} py=${JSON.stringify(b)}`;
  }
  const aKeys = Object.keys(a).sort();
  const bKeys = Object.keys(b).sort();
  if (aKeys.length !== bKeys.length) return `${path}: keys js=${aKeys.length} py=${bKeys.length}`;
  for (let index = 0; index < aKeys.length; index += 1) if (aKeys[index] !== bKeys[index]) return `${path}: key order ${aKeys[index]} vs ${bKeys[index]}`;
  for (const key of aKeys) {
    const problem = diff(a[key], b[key], `${path}.${key}`);
    if (problem) return problem;
  }
  return null;
}

const rows = [];
for (const file of files) {
  const name = file.replace(/\.yaml$/, "");
  const text = readFileSync(resolve(presetDir, file), "utf8");
  const parsed = fromYaml(text);
  const expected = bundle.presets[name];
  if (!expected) {
    rows.push({ name, verdict: "SKIP", detail: "not in bundle" });
    continue;
  }
  const problem = diff(parsed, expected);
  if (problem) failures += 1;
  rows.push({ name, verdict: problem ? "FAIL" : "PASS", detail: problem ?? `${text.split("\n").length} lines, ${Object.keys(parsed).length} top-level keys` });

  // Round-trip: what the app writes must read back identically.
  const again = fromYaml(toYaml(parsed));
  const roundProblem = diff(again, parsed);
  if (roundProblem) {
    failures += 1;
    rows.push({ name: `${name} (round-trip)`, verdict: "FAIL", detail: roundProblem });
  } else {
    rows.push({ name: `${name} (round-trip)`, verdict: "PASS", detail: "toYaml → fromYaml identical" });
  }
}

for (const row of rows) console.log(`${row.verdict.padEnd(5)} ${row.name.padEnd(28)} ${row.detail}`);
console.log(`\n${files.length} preset files parsed, ${failures} failures`);
process.exit(failures ? 1 : 0);
