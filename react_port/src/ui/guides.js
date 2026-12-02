// guides.js — `PAGE_GUIDES` from `ui/widgets/controls.py`, verbatim.
// Every page shows its own “How to use this page” box, same text as Streamlit.

export const PAGE_GUIDES = {
  presets: {
    purpose: "Start from a ready-made set of assumptions instead of editing every field.",
    steps: [
      "Pick a preset from the dropdown — `baseline` is the clean default (no controls).",
      "Read the JSON summary to see what it changes (shocks, drift, recovery, lapse).",
      "Click **Use as session assumptions**, then go to *Data generation*.",
    ],
  },
  assumptions_editor: {
    purpose: "Fine-tune the assumptions that drive the simulation.",
    steps: [
      "Set the **study window**, **number of policies**, and **expected basis**.",
      "Set **claim targets** — the claim count each benefit should hit (keeps A/E ≈ 1).",
      "Edit **control rows** (drift/vol/shocks/IP recovery) in the table, then **Apply**.",
      "Load/save YAML via **File I/O**; press **Apply** after each change (not auto-saved).",
    ],
  },
  data_generation: {
    purpose: "Run the deterministic pipeline to create the dataset you will analyse.",
    steps: [
      "Tick **Quick run** for a fast 20,000-policy sample (untick for the full book).",
      "Click **Generate** — the whole page refreshes with the new result.",
      "Optionally **Save store** to disk to reload it later on *Data loading*.",
      "Generation is deterministic (fixed seed): same assumptions give the same output.",
    ],
  },
  data_loading: {
    purpose: "Reload a dataset saved with `experience generate --out DIR` (or *Save store*).",
    steps: [
      "Enter the store directory (default `artifacts/store`).",
      "Click **Load store** — the analysis pages switch to the loaded data.",
    ],
  },
  lapse: {
    purpose: "Inspect (and switch on/off) the benefit-level premium lapse model.",
    steps: [
      "View base annual lapse rates and multiplier maps (age, gender, occupation, smoker).",
      "Click **Disable lapse** / **Reset lapse to default** to change the model.",
      "The **Lapse outcomes** table shows how many policies lapsed in the current dataset.",
    ],
  },
  rate_tables: {
    purpose: "Read the two independent rate layers behind the simulation.",
    steps: [
      "*Layer A (base rates)* drives **actuals**: incidence by age, occupation, recovery.",
      "*Layer B (actuarial assumptions)* drives the **expected** basis used for A/E.",
      "By default Layer B = Layer A, so baseline A/E ≈ 1. Diverge them to watch A/E move.",
    ],
  },
  reports: {
    purpose: "Export A/E charts (PNG), A/E tables (CSV) and a summary JSON.",
    steps: [
      "Set the **output directory** (default `artifacts/report`).",
      "Click **Generate report** — PNG charts, CSV tables and `summary.json`.",
    ],
  },
  ae_analysis: {
    purpose: "The main view: Actual vs Expected (A/E) for incidence and IP termination.",
    steps: [
      "Pick a **benefit** to see claim count and overall A/E (≈1.0 = matches assumptions).",
      "Read the charts: **A/E by year** (trend) and **A/E by age** (age gradient).",
      "The **Detail** table is the full age × gender × year grid.",
      "For **IP only**, termination A/E compares observed return-to-work rates vs assumed.",
    ],
  },
  analysis_claims: {
    purpose: "Inspect the individual claim records that were generated.",
    steps: [
      "Pick a **benefit** to see its claim count and **outcome distribution**.",
      "Scroll **Claim records** for per-claim detail (diagnosis, onset, duration, reason).",
    ],
  },
  analysis_exposure: {
    purpose: "Inspect the policy book (exposure) that the claims were drawn from.",
    steps: [
      "See the **policy count** and the **study window**.",
      "*Demographics* — gender, occupation, smoker, channel distributions.",
      "*Policy terms* — issue/expiry year profiles. *Lapse outcomes* / *Data* — raw frame.",
    ],
  },
  analysis_rates: {
    purpose: "View the benchmark (expected-basis) grid stored with the dataset.",
    steps: [
      "Pick a **benefit** to see the age/gender benchmark cells used for its A/E.",
    ],
  },
};

/** Home-page copy, verbatim from `main.py`. */
export const GETTING_STARTED = `
This app generates a **deterministic** life-insurance claims book and measures the
**Actual vs Expected (A/E)** experience. The recommended flow is:

1. **Presets** — choose a starting set of assumptions (or keep the defaults in the sidebar).
2. **Assumptions editor** — *(optional)* tweak the study window, claim targets and the
   date-bounded controls (drift / volatility / shocks / IP recovery).
3. **Data generation** — build the dataset. The sidebar **Generate now** button does the same thing.
4. **A/E analysis** — read the results: incidence A/E per benefit, plus the IP
   termination (recovery) A/E.
5. **Explore** — drill into *Claims*, *Exposure*, *Benchmark tables* and *Rate tables*.
6. **Headless reports** — export PNG charts and a summary JSON to disk.
7. **Data loading** — reload a saved store later.

> Every page has a **“How to use this page”** box at the top.
`;

export const KEY_CONCEPTS = `
- **Benefits** — four lines: **Death**, **CI** (Critical Illness),
  **TPD** (Total Permanent Disability) and **IP** (Income Protection).
- **A/E (Actual ÷ Expected)** — ≈ **1.0** means the generated experience matches
  your assumptions; **> 1** = more claims than expected, **< 1** = fewer.
- **Layer A (base rates)** drives the *actuals*; **Layer B (actuarial
  assumptions)** drives the *expected* denominator. By default they are equal,
  so baseline A/E ≈ 1.
- **Controls** (drift / volatility / shocks / IP recovery) are date-bounded
  multipliers that touch *actuals only* — that is what makes their effect visible
  in A/E while the baseline stays at 1.
- **Determinism** — one RNG stream from a fixed seed (default 42): the same
  assumptions always reproduce the same output.
`;
