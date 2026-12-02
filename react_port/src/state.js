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
  const [pythonRoundtrip, setPythonRoundtrip] = useState(null);
  const generating = useRef(false);

  // Start-up: inflate the embedded bundle (Python's defaults, presets, constants
  // and one real generated dataset) and show that dataset immediately.
  useEffect(() => {
    let cancelled = false;
    loadBundle()
      .then((loaded) => {
        if (cancelled) return;
        configureRuntime(loaded);
        setBundle(loaded);
        setAssumptions(structuredClone(loaded.defaults));
        if (loaded.run?.exposure) {
          const built = buildViews({
            assumptions: loaded.run.assumptions ?? loaded.defaults,
            exposure: loaded.run.exposure,
            claims: loaded.run.claims,
            benchmarks: loaded.run.benchmarks,
            ae: loaded.run.ae,
            terminationAe: loaded.run.terminationAe,
            summary: loaded.run.summary,
          });
          setViews(built);
          setViewsSource("Embedded Python sample run (seed 42)");
          setPythonRoundtrip(verifyAgainstPython(loaded.run, built));
        }
      })
      .catch((error) => setLoadError(String(error?.message ?? error)));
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
    pythonRoundtrip,
    benefits: BENEFITS,
  };
}

/**
 * The embedded run block is Python's own output; when the JS analysis reproduces
 * its overall A/E exactly, the port is proven live in the browser. Returns a
 * small `{maxDelta, pass}` report for the home page badge.
 */
function verifyAgainstPython(run, built) {
  try {
    let maxDelta = 0;
    for (const benefit of BENEFITS) {
      const expected = run.summary?.benefits?.[benefit]?.overall_ae;
      const actual = built.summary?.benefits?.[benefit]?.overall_ae;
      if (typeof expected === "number" && typeof actual === "number") {
        maxDelta = Math.max(maxDelta, Math.abs(expected - actual));
      }
    }
    // Pre-formatted here so the badge never re-formats a value in the view.
    let text = "0.00e+0";
    if (maxDelta > 0) {
      const exponent = Math.floor(Math.log10(maxDelta));
      text = `${(maxDelta / 10 ** exponent).toFixed(2)}e${exponent >= 0 ? "+" : "-"}${Math.abs(exponent)}`;
    }
    return { maxDelta, text, pass: maxDelta < 5e-4 };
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
