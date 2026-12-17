# JS port contract (engine ↔ UI)

Everything below is the **fixed interface** between the ported engine (`src/core/`)
and the React UI (`src/ui/`). Both sides code against it; do not change it
without changing both sides and this file.

## Frame — the one data shape

```js
{ columns: string[], data: { [column: string]: Array } }   // column-oriented
```

* `data[col][i]` is the cell in row `i`. Length of every column equals row count.
* Dates are ISO `YYYY-MM-DD` strings. Booleans are `true/false`. Numbers are numbers,
  missing is `null` (never `NaN`, never `undefined`).
- Numbers that came from a float column may carry full double precision.
* Produced by the engine, consumed by the UI (`<Grid frame={…}/>`) and by the CSV
  writer. `frames.js` provides the helpers: `makeFrame(columns, data)`, `emptyFrame`,
  `frameFromRows(columns, rows)`, `rows(frame)`, `col(frame, name)`, `filterRows`,
  `groupBySum`, `valueCounts`, `toCsv(frame)`, `fromCsv(text, types)`, `sortFrame`.

## RNG (`core/rng.js`)

```js
makeRng(seed) -> rng   // deterministic, integer seed, any uint32-range value
rng.u32()      // uint32
rng.next()     // float64 in [0,1)
rng.bool(p)
rng.uniform(lo, hi)
rng.normal(mu = 0, sigma = 1)          // Marsaglia polar
rng.lognormal(mu, sigma)               // exp(normal)
rng.poisson(lambda)                    // Knuth small-lambda, transformed large
rng.binomial(n, p)
rng.randint(n)                         // integer in [0, n)
rng.weighted(weights)                  // index picked by weight vector
rng.choice(items, weights?)            // one item
rng.shuffle(arr)                       // in-place Fisher-Yates
rng.sampleIndices(n, k)                // k distinct indices < n (k <= n)
```

The JS stream is **not** numpy's PCG64 stream: identical seed ⇒ statistically
equivalent data, not identical rows. Everything deterministic (rate tables,
benchmark/expected arithmetic, A/E given the same frames) *is* exact.

## Pipeline (`core/pipeline.js`)

```js
async runPipeline(assumptions, { onProgress = () => {} } = {}) -> {
  assumptions,          // normalised copy actually used
  store: {
    exposure: Frame,
    claims: { Death, CI, TPD, IP },        // Frame per benefit key
    benchmarks: { Death, CI, TPD, IP },    // Frame per benefit key
    metadata: { seed, fingerprint, assumptions },
  },
  ae: { Death, CI, TPD, IP },              // columns Age,Gender,Year,Actual,Expected,AE
  terminationAe: { IP },                   // Diagnosis,DurationMonth,Exposed,Recovered,ObservedRate,AssumedRate,AE
  summary: { n_policies, fingerprint, benefits: { Death: { claims, overall_ae, overall_termination_ae? }, ... } },
}
```

Column names and order **must** equal the Python frames (see `parity/input/*.csv`,
`parity/analysis/*.csv`). Benefit keys are the strings `"Death" | "CI" | "TPD" | "IP"`.

`onProgress({ phase, done, total })` is called at least a few times per second; the
implementation yields to the event loop between phases and inside long loops
(`await yieldToUi()`), so the browser stays responsive during a 250 000-policy run.

## Assumptions (`core/assumptions.js`)

Plain JSON object with the **same field names and values** as
`Assumptions.model_dump(mode="json")` — the Python side dumps it into
`sample/bundle.json` under `defaults` and `presets`, so the numbers are copied,
not retyped.

```js
defaultAssumptions()               // deep clone of the dumped defaults
applyPreset(name, bundle)          // deep clone of bundle.presets[name]
patchAssumptions(a, changes)       // immutable update -> new object
validateAssumptions(a)             // -> { ok, errors: string[] } (mirrors pydantic validators)
toYaml(a) / fromYaml(text)         // YAML subset for this schema (round-trip exact)
fingerprint(a)                     // 16 hex chars, sha-256 over canonical JSON
summaryFrameRows(a)                // for the Presets page JSON view
```

## Analysis (`core/analysis.js`)

```js
expectedCounts(benefit, exposure, a)   // per age/gender/year cell, Layer B
buildBenchmarks(exposure, a, cells)    // benchmark Frames (wide: Age,Gender,<XxxRatePer1000_YYYY>)
computeAe(store, a, cells?)            // { benefit: Frame }
overallAe(aeFrame) / overallTerminationAe(termFrame)
computeTerminationAe(store, a)         // { IP: Frame }
```

Given the *same* frames the Python engine produced (read from `parity/input/*.csv`),
the JS analysis must reproduce `parity/analysis/*.csv` within `1e-9` relative.

## Store I/O (`core/store.js`, `core/zip.js`)

```js
storeFiles(store, assumptions)  // -> [{ name, text }] CSV per frame + benchmarks/<b>.csv + metadata.json
storeFromFiles(fileList)        // parse a dropped/loaded store (CSV + metadata.json) -> store
zipFiles(files)                 // -> Uint8Array (store/deflate ZIP, CRC-32)
reportFiles(ae, store, summary)  // headless report artifacts: per-benefit A/E CSV, summary.json, chart SVG/PNG
```

## Boot sample (self-generated)

`sample/bundle.json` carries `defaults`, `presets`, `presetNotes`, `presetOrder`
and one real Python `run`. **The shipped page embeds the config only** — `build.mjs`
strips `run` — and boots by generating its own 20,000-policy seed-42 sample in-browser;
reproducibility (same seed ⇒ same rows, same A/E to 6 dp) is what the badge asserts.
Python's exact numbers stay available two ways: `test/parity.mjs` against the fixtures
on disk, and the on-demand `store-250k.json.gz` fetch on the Data loading page.

```js
core/data.js: loadBundle()  // browser: window.__LIE_DATA__ -> DecompressionStream('gzip'); node: read+gunzip file
```

## Parity harness

* `test/parity.mjs` — deterministic: JS analysis on Python frames vs Python A/E.
* `test/genparity.mjs` — statistical: JS generator vs `parity/stats/*.json` per scenario.

Tolerances (statistical, from independent RNG streams, n = 20 000 policies):

| quantity | tolerance |
| --- | --- |
| claim count per benefit (target-driven) | exact to ±0.4 % |
| outcome mix (Accepted/Declined/…) | ±1.0 pp absolute |
| demographic mix (gender/smoker/occupation/channel/state) | ±1.0 pp absolute |
| lapse rate per benefit | ±1.0 pp absolute |
| overall A/E per benefit | ±0.05 |
| A/E in a control year (shock/drift) | same direction and ≥ 80 % of the Python delta |
| sum-insured mean / median | ±2 % relative |
| benchmark cell (Expected) given same exposure | exact to 1e-9 relative |
