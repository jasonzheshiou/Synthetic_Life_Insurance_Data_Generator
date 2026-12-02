// fullstore.mjs — the page stays small and the full book arrives on demand.
//
// Checks three things end to end over real HTTP with the real loader:
//   1. dist/life-experience.html is still a ~2.5 MB single file (no embedded 250k),
//   2. the gzipped store beside it decompresses and rehydrates through
//      `fetchFullStore` (fetch + DecompressionStream + storeFromJson),
//   3. the adopted dataset is the real 250,000-policy run with A/E near 1.
import { createServer } from "node:http";
import { readFile, stat } from "node:fs/promises";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { configureRuntime } from "../src/core/constants.js";
import { FULL_STORE_FILE, fetchFullStore } from "../src/core/storeIO.js";
import { nrow } from "../src/core/frames.js";
import { loadBundleSync } from "../scripts/node-data.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.resolve(here, "../dist");
let failures = 0;
const check = (name, pass, detail = "") => {
  if (!pass) failures += 1;
  console.log(`${pass ? "ok  " : "FAIL"} ${name}${detail ? ` — ${detail}` : ""}`);
};

configureRuntime(loadBundleSync());

const htmlPath = path.join(dist, "life-experience.html");
if (!existsSync(htmlPath)) {
  console.error("dist/life-experience.html missing — run npm run build first");
  process.exit(1);
}
const html = await stat(htmlPath);
check("single file stays small", html.size < 3_000_000, `${(html.size / 1024 / 1024).toFixed(2)} MB`);

const storePath = path.join(dist, FULL_STORE_FILE);
if (!existsSync(storePath)) {
  console.error(`${FULL_STORE_FILE} missing — run scripts/export_react_fixtures.py`);
  process.exit(1);
}
const store = await stat(storePath);
check("full store published beside the page", store.size > 1_000_000, `${(store.size / 1024 / 1024).toFixed(2)} MB gzipped`);

const TYPES = { ".html": "text/html", [".gz"]: "application/gzip", ".json": "application/json" };
const server = createServer(async (req, res) => {
  try {
    const file = path.join(dist, path.normalize(decodeURIComponent(req.url.split("?")[0])));
    const body = await readFile(file);
    res.writeHead(200, { "content-type": TYPES[path.extname(file)] ?? "application/octet-stream", "content-length": body.length });
    res.end(body);
  } catch {
    res.writeHead(404).end("nope");
  }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const base = `http://127.0.0.1:${server.address().port}/`;

const phases = [];
const built = await fetchFullStore(base + FULL_STORE_FILE, (p) => phases.push(p.phase));
server.close();

check("progress callbacks fired", ["download", "inflate", "parse"].every((p) => phases.includes(p)), phases.join(","));
check("250,000 policies adopted", nrow(built.exposure) === 250_000, `${nrow(built.exposure).toLocaleString("en-US")}`);
const ae = Object.fromEntries(Object.entries(built.summary?.benefits ?? {}).map(([b, v]) => [b, v.overall_ae]));
check("A/E close to 1 after load", Object.values(ae).every((v) => v > 0.9 && v < 1.1), JSON.stringify(ae));
check("claims frames carried", Object.values(built.claims).every((f) => nrow(f) > 0), Object.entries(built.claims).map(([b, f]) => `${b}:${nrow(f)}`).join(" "));
check("benchmarks + A/E frames present", Object.keys(built.benchmarks ?? {}).length === 4 && Object.keys(built.ae ?? {}).length === 4);

console.log(failures ? `\n${failures} check(s) failed` : "\nall full-store checks passed");
process.exit(failures ? 1 : 0);
