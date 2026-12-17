// data.js — the embedded fixture bundle, browser side (no node imports so the
// esbuild browser bundle stays self-contained).
//
// The single-file build embeds `sample/bundle.json` gzip+base64 in
// `window.__LIE_DATA__`; the node parity harness uses `scripts/node-data.mjs`.

let cached = null;

async function inflate(bytes) {
  if (typeof DecompressionStream !== "undefined") {
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    return JSON.parse(await new Response(stream).text());
  }
  throw new Error("This browser has no DecompressionStream; use a recent Chromium/Firefox.");
}

/** Resolve the fixture bundle: { defaults, presets, presetNotes, presetOrder } (build.mjs strips `run`). */
export async function loadBundle() {
  if (cached) return cached;
  const packed = typeof window !== "undefined" ? window.__LIE_DATA__ : null;
  if (!packed) {
    throw new Error(
      "No embedded data. Build the single file with `node build.mjs` after `scripts/export_react_fixtures.py`.",
    );
  }
  const binary = atob(packed);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  cached = await inflate(bytes);
  return cached;
}

export function bundleReady() {
  return Boolean(cached || (typeof window !== "undefined" && window.__LIE_DATA__));
}

export default loadBundle;
