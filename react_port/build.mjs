// build.mjs — bundle src/main.js + styles.css + the sample bundle into ONE
// self-contained HTML file (dist/life-experience.html) that opens from file:// or
// any static host (GitHub Pages). React is bundled in; the only external request
// is Google Fonts.
import { build } from "esbuild";
import { readFileSync, writeFileSync, mkdirSync, existsSync, copyFileSync, statSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));

const result = await build({
  entryPoints: [path.join(here, "src/main.js")],
  bundle: true,
  format: "iife",
  target: "es2020",
  minify: true,
  jsx: "automatic",
  loader: { ".js": "jsx" },
  define: { "process.env.NODE_ENV": '"production"' },
  write: false,
  logLevel: "warning",
});
const js = result.outputFiles[0].text;
const css = readFileSync(path.join(here, "src/styles.css"), "utf8");

// Sample bundle: gzipped JSON (defaults + presets + one real generated dataset)
// so a fresh browser anywhere opens with real figures and no server.
let dataB64 = "";
const dataPath = path.join(here, "sample/bundle.json");
if (existsSync(dataPath)) {
  // Ship config only. The bundle on disk also holds Python's 20k `run` (the
  // parity fixtures' anchor); the page does NOT need it — the app generates its
  // own seed-42 sample on open and proves it is reproducible. Exact Python
  // numbers remain available on demand as store-250k.json.gz (Data loading).
  const bundle = JSON.parse(readFileSync(dataPath, "utf8"));
  delete bundle.run;
  const gz = gzipSync(JSON.stringify(bundle), { level: 9 });
  dataB64 = gz.toString("base64");
  console.log(`embedded config bundle: ${(gz.length / 1024).toFixed(0)} KiB gzipped (dataset not embedded)`);
} else {
  console.log("sample/bundle.json: MISSING — run scripts/export_react_fixtures.py");
}

const template = readFileSync(path.join(here, "template.html"), "utf8");
// Function replacers: a minified bundle can contain "$&" or "$'" and a string
// replacement would expand those as regex placeholders, shredding the JS.
const html = template
  .replaceAll("/*__CSS__*/", () => css)
  .replaceAll("__DATA_B64__", () => dataB64)
  .replace("/*__JS__*/", () => js);

mkdirSync(path.join(here, "dist"), { recursive: true });
const out = path.join(here, "dist/life-experience.html");
writeFileSync(out, html);
writeFileSync(path.join(here, "dist/index.html"), html);
console.log(`wrote ${out} (${(html.length / 1024 / 1024).toFixed(2)} MB)`);

// The full-size store ships NEXT to the page, not inside it: the single file stays
// small and *Data loading* fetches this on demand. GitHub Pages serves it as-is and
// the browser gunzips it with DecompressionStream.
const storeSrc = path.join(here, "sample/store-250k.json.gz");
const storeOut = path.join(here, "dist/life-experience-store-250k.json.gz");
if (existsSync(storeSrc)) {
  copyFileSync(storeSrc, storeOut);
  copyFileSync(storeSrc, path.join(here, "dist/index-store-250k.json.gz"));
  console.log(`store alongside: ${(statSync(storeOut).size / 1024 / 1024).toFixed(2)} MB gzipped`);
} else {
  console.log("store alongside: none (set LIE_SKIP_FULL_STORE=1 during export)");
}
