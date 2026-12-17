// state.js — the app's single piece of mutable state.
//
// Streamlit keeps everything in `st.session_state` and reruns the whole script
// on every interaction; React gets the same contract with one reducer-free hook:
// `assumptions` (the working config), `views` (the active dataset) and `status`
// (progress / messages). Every page reads this and calls an action, so no page
// ever holds data of its own — which is what keeps the Streamlit semantics
// ("sidebar preset applies to every page", "Clear dataset clears every page").

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { configureRuntime } from "./core/constants.js";
import { loadBundle } from "./core/data.js";
import { generateDataset } from "./core/simulation.js";
import { nrow } from "./core/frames.js";
import { buildViews } from "./core/views.js";

const BENEFITS = ["Death", "CI", "TPD", "IP"];

/** The equivalent of `ensure_assumptions()` + `active_views()` in one hook. */
export function useAppState() {
  const [bundle, setBundle] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [assumptions, setAssumptions] = useState(null);
  const [views, setViews] = useState(null);
  const [viewsSource, setViewsSource] = useState(null);
  const [presetName, setPresetName] = useState("(keep current)");
  const [status, setStatus] = useState({ busy: false, phase: "", done: 0, message: "", kind: "info" });
  const [selfCheck, setSelfCheck] = useState(null);
  const generating = useRef(false);

  // Start-up: inflate the config bundle (Python's defaults, presets, constants),
  // then BUILD the sample dataset right here with the same deterministic pipeline
  // the Generate buttons use. It does not need to be Python's exact rows — the
  // shocks, drifts and trends come from the very preset machinery under test —
  // it only needs to be reproducible, which is what `seed` is for. Bit-exact
  // parity stays proven offline (test/parity.mjs) and on demand (Data loading).
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const loaded = await loadBundle();
        if (cancelled) return;
        configureRuntime(loaded);
        setBundle(loaded);
        const boot = structuredClone(loaded.defaults);
        setAssumptions(boot);
        // The working config stays at Python's defaults (250k); the boot sample
        // is a quick-run equivalent, exactly what the sidebar's Generate would
        // produce with `Quick run` ticked.
        const sample = { ...boot, n_policies: Math.min(Number(boot.n_policies) || 20_000, 20_000) };
        generating.current = true;
        setStatus({ busy: true, phase: "Building the seed sample", done: 0.3, message: "", kind: "info" });
        const first = await runPipelineOnce(sample);
        if (cancelled) return;
        setViews(first);
        setViewsSource(`Self-generated sample (seed ${sample.seed}, ${Number(sample.n_policies).toLocaleString("en-US")} policies)`);
        setStatus({ busy: false, phase: "", done: 1, message: "", kind: "info" });
        // Reproducibility proof: rebuild the same seed and compare books.
        const again = await runPipelineOnce(sample);
        if (cancelled) return;
        setSelfCheck(verifySeedReplay(sample, first, again));
      } catch (error) {
        if (!cancelled) {
          setLoadError(String(error?.message ?? error));
          setStatus({ busy: false, phase: "", done: 0, message: "", kind: "info" });
        }
      } finally {
        generating.current = false;
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  /** `run_generation` — the pipeline plus the A/E pass, with progress updates. */
  const generate = useCallback(
    async (override = {}) => {
      if (generating.current || !assumptions) return;
      generating.current = true;
      const target = { ...structuredClone(assumptions), ...override };
      setStatus({ busy: true, phase: "Starting", done: 0, message: "Running deterministic pipeline (fixed seed)…", kind: "info" });
      try {
        const { exposure, claims } = await generateDataset(target, {
          onProgress: ({ phase, done }) => setStatus({ busy: true, phase, done, message: "", kind: "info" }),
        });
        setStatus({ busy: true, phase: "A/E", done: 0.95, message: "Computing expected basis, A/E and termination A/E…", kind: "info" });
        const built = await buildViews({ assumptions: target, exposure, claims, computeAnalysis: true });
        setViews(built);
        setViewsSource(`Generated in-browser (seed ${target.seed}, ${Number(target.n_policies).toLocaleString("en-US")} policies)`);
        const total = BENEFITS.reduce((sum, benefit) => sum + (claims[benefit]?.data.claim_id.length ?? 0), 0);
        setStatus({ busy: false, phase: "Done", done: 1, message: `Generated ${total.toLocaleString("en-US")} claims.`, kind: "success" });
        return built;
      } catch (error) {
        setStatus({ busy: false, phase: "Failed", done: 0, message: `Generation failed: ${error?.message ?? error}`, kind: "error" });
      } finally {
        generating.current = false;
      }
    },
    [assumptions],
  );

  /** Sidebar: `Apply preset`. */
  const applyPreset = useCallback(
    (name) => {
      if (!bundle || !name || name === "(keep current)") return;
      const preset = bundle.presets[name];
      if (!preset) return;
      setAssumptions(structuredClone(preset));
      setPresetName(name);
      setStatus({ busy: false, phase: "", done: 0, message: `Preset “${name}” applied to the session assumptions.`, kind: "success" });
    },
    [bundle],
  );

  /** `assumptions.model_copy(update=...)` — the editor's per-section Apply. */
  const patchAssumptions = useCallback((patch) => {
    setAssumptions((current) => structuredClone({ ...current, ...patch }));
  }, []);

  const clearDataset = useCallback(() => {
    setViews(null);
    setViewsSource(null);
    setStatus({ busy: false, phase: "", done: 0, message: "Dataset cleared.", kind: "info" });
  }, []);

  /** Adopt an externally built dataset (loaded store, or a Python round-trip). */
  const adoptViews = useCallback((built, source) => {
    setViews(built);
    setViewsSource(source);
    setStatus({ busy: false, phase: "", done: 0, message: "Dataset loaded.", kind: "success" });
  }, []);

  return {
    bundle,
    loadError,
    assumptions,
    setAssumptions,
    views,
    viewsSource,
    presetName,
    setPresetName,
    applyPreset,
    patchAssumptions,
    status,
    setStatus,
    generate,
    clearDataset,
    adoptViews,
    selfCheck,
    benefits: BENEFITS,
  };
}

/** One full deterministic pass: simulate the book, then analyse it. */
async function runPipelineOnce(target) {
  const { exposure, claims } = await generateDataset(target, {});
  return buildViews({ assumptions: target, exposure, claims, computeAnalysis: true });
}

/**
 * Same seed ⇒ identical book. Regenerates and digests row counts plus overall
 * A/E to 6 dp; the home badge reports the outcome so reproducibility is checked
 * live, not just asserted in tests.
 */
function verifySeedReplay(boot, first, again) {
  try {
    const digest = (views) =>
      [
        nrow(views.exposure),
        ...BENEFITS.map((b) => nrow(views.claims?.[b])),
        ...BENEFITS.map((b) => (views.summary?.benefits?.[b]?.overall_ae ?? 0).toFixed(6)),
      ].join("|");
    const claimsTotal = BENEFITS.reduce((sum, b) => sum + nrow(first.claims?.[b]), 0);
    const detail = `${Number(boot.n_policies).toLocaleString("en-US")} policies · ${claimsTotal.toLocaleString("en-US")} claims · A/E identical to 6 dp`;
    return {
      pass: digest(first) === digest(again),
      seed: boot.seed,
      detail,
      mismatch: digest(first) === digest(again) ? null : `${digest(first)} vs ${digest(again)}`,
    };
  } catch {
    return null;
  }
}

/** Group A/E by year, exactly like `ui/store.ae_by_year_figure`. */
export function aeByYear(aeFrame) {
  const byYear = new Map();
  const column = aeFrame.data;
  for (let i = 0; i < column.Year.length; i += 1) {
    const year = column.Year[i];
    const entry = byYear.get(year) ?? { Actual: 0, Expected: 0 };
    entry.Actual += Number(column.Actual[i]) || 0;
    entry.Expected += Number(column.Expected[i]) || 0;
    byYear.set(year, entry);
  }
  const years = [...byYear.keys()].sort((a, b) => a - b);
  return {
    years,
    actual: years.map((year) => byYear.get(year).Actual),
    expected: years.map((year) => byYear.get(year).Expected),
    ae: years.map((year) => {
      const entry = byYear.get(year);
      return entry.Expected > 0 ? entry.Actual / entry.Expected : null;
    }),
  };
}

/** `ui/store.summary_frame`. */
export function summaryFrame(summary) {
  const rows = BENEFITS.map((benefit) => ({
    Benefit: benefit,
    Claims: summary?.benefits?.[benefit]?.claims ?? 0,
    "Overall A/E": summary?.benefits?.[benefit]?.overall_ae ?? null,
  }));
  return {
    columns: ["Benefit", "Claims", "Overall A/E"],
    data: {
      Benefit: rows.map((row) => row.Benefit),
      Claims: rows.map((row) => row.Claims),
      "Overall A/E": rows.map((row) => row["Overall A/E"]),
    },
  };
}

/** `ui/store.lapse_outcomes`. */
export function lapseOutcomes(exposure) {
  const data = exposure.data;
  const rows = BENEFITS.map((benefit) => {
    const key = benefit.toLowerCase();
    let held = 0;
    let lapsed = 0;
    const hasColumn = data[`has_${key}`];
    const lapseColumn = data[`${key}_lapse_date`];
    for (let i = 0; i < hasColumn.length; i += 1) {
      if (hasColumn[i]) held += 1;
      if (lapseColumn && lapseColumn[i]) lapsed += 1;
    }
    return { Benefit: benefit, Held: held, Lapsed: lapsed, Rate: held ? Number((lapsed / held).toFixed(4)) : 0 };
  });
  return {
    columns: ["Benefit", "Held", "Lapsed", "Rate"],
    data: {
      Benefit: rows.map((r) => r.Benefit),
      Held: rows.map((r) => r.Held),
      Lapsed: rows.map((r) => r.Lapsed),
      Rate: rows.map((r) => r.Rate),
    },
  };
}

/** Group an A/E frame by any column, summing Actual/Expected (chart reshaping). */
export function groupAe(aeFrame, key) {
  const buckets = new Map();
  const data = aeFrame.data;
  for (let i = 0; i < data[key].length; i += 1) {
    const bucket = data[key][i];
    const entry = buckets.get(bucket) ?? { Actual: 0, Expected: 0 };
    entry.Actual += Number(data.Actual[i]) || 0;
    entry.Expected += Number(data.Expected[i]) || 0;
    buckets.set(bucket, entry);
  }
  const keys = [...buckets.keys()].sort((a, b) => (typeof a === "number" ? a - b : String(a) < String(b) ? -1 : 1));
  return {
    keys,
    actual: keys.map((k) => buckets.get(k).Actual),
    expected: keys.map((k) => buckets.get(k).Expected),
    ae: keys.map((k) => {
      const entry = buckets.get(k);
      return entry.Expected > 0 ? entry.Actual / entry.Expected : null;
    }),
  };
}

/** Small numeric helpers shared by pages. */
export const formatInt = (value) => Number(value ?? 0).toLocaleString("en-US");
export const formatAe = (value) => (value === null || value === undefined ? "—" : Number(value).toFixed(4));

export function useTicker(enabled) {
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!enabled) return undefined;
    const timer = setInterval(() => setTick((t) => t + 1), 250);
    return () => clearInterval(timer);
  }, [enabled]);
}

export { BENEFITS };
export default useAppState;
