// app.jsx — the shell: sidebar, navigation and page routing.
//
// Streamlit ships a multi-page app (one file per page, URLs like
// `/data_generation`) and a shared `render_sidebar()` call in every page. The
// single-file React port keeps both properties: the same sidebar on every page
// and a real URL per page, using the hash (`#/ae_analysis`) so bookmarks and
// shared links work from a static file.

import { useEffect, useState } from "react";
import { useAppState, formatInt } from "./state.js";
import { Button, ButtonRow, Caption, Notice, Progress } from "./ui/widgets.js";
import { Home } from "./ui/slides/analysis.js";
import { AeAnalysis, ClaimsAnalysis, ExposureAnalysis, BenchmarkTables } from "./ui/slides/analysis.js";
import { Presets, AssumptionsEditor, LapseModel, RateTables } from "./ui/slides/config.js";
import { DataGeneration, Reports, DataLoading } from "./ui/slides/dataops.js";

/** `_PAGE_MAP` from `main.py`, verbatim labels and icons. */
export const PAGES = [
  { key: "home", label: "main", title: "Life Insurance Experience", component: Home },
  { key: "presets", label: "presets", title: "Presets", component: Presets },
  { key: "assumptions_editor", label: "assumptions editor", title: "Assumptions editor", component: AssumptionsEditor },
  { key: "data_generation", label: "data generation", title: "Data generation", component: DataGeneration },
  { key: "ae_analysis", label: "ae analysis", title: "A/E analysis", component: AeAnalysis },
  { key: "analysis_claims", label: "analysis claims", title: "Claims analysis", component: ClaimsAnalysis },
  { key: "analysis_exposure", label: "analysis exposure", title: "Exposure analysis", component: ExposureAnalysis },
  { key: "analysis_rates", label: "analysis rates", title: "Benchmark tables", component: BenchmarkTables },
  { key: "rate_tables", label: "rate tables", title: "Rate tables", component: RateTables },
  { key: "lapse", label: "lapse", title: "Lapse model", component: LapseModel },
  { key: "reports", label: "reports", title: "Headless reports", component: Reports },
  { key: "data_loading", label: "data loading", title: "Data loading", component: DataLoading },
];

const PAGE_LINKS = [
  ["presets", "Presets: start from a ready-made assumptions file", "📋"],
  ["assumptions_editor", "Assumptions editor: window, targets, controls; save YAML", "⚙️"],
  ["data_generation", "Data generation: run the pipeline to build the dataset", "🚀"],
  ["ae_analysis", "A/E analysis: main view (incidence + IP termination A/E)", "📈"],
  ["analysis_claims", "Claims analysis: inspect individual claim records", "🧾"],
  ["analysis_exposure", "Exposure analysis: the policy book (demographics, lapse)", "👥"],
  ["analysis_rates", "Benchmark tables: expected-basis age/gender grid", "🔢"],
  ["rate_tables", "Rate tables: Layer A (actuals) and Layer B (expected)", "🗂️"],
  ["lapse", "Lapse model: view/switch the premium lapse model", "📉"],
  ["reports", "Headless reports: export PNG charts + summary JSON", "🖼️"],
  ["data_loading", "Data loading: reload a previously saved store", "📂"],
];

export function App() {
  const app = useAppState();
  const [page, setPage] = useState(() => (window.location.hash || "#/home").replace("#/", ""));
  // Streamlit's sidebar collapses on desktop and turns into an overlay drawer on a
  // phone; the port keeps both behaviours with one boolean.
  const [sideOpen, setSideOpen] = useState(() => window.innerWidth > 900);

  useEffect(() => {
    const onHashChange = () => setPage((window.location.hash || "#/home").replace("#/", ""));
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const navigate = (key) => {
    window.location.hash = `#/${key}`;
    setPage(key);
    if (window.innerWidth <= 900) setSideOpen(false);
  };

  if (app.loadError) {
    return (
      <div className="lie-main">
        <h1>Life Insurance Experience</h1>
        <Notice kind="error">Could not load the embedded dataset: {app.loadError}</Notice>
      </div>
    );
  }
  if (!app.assumptions) {
    return (
      <div className="lie-main">
        <h1>Life Insurance Experience</h1>
        <Progress done={0.1} label="Inflating the embedded dataset…" />
      </div>
    );
  }

  const current = PAGES.find((entry) => entry.key === page) ?? PAGES[0];
  const { component: Page, title } = { component: current.component, title: current.label };
  const assumptions = app.assumptions;

  return (
    <>
    <div className={`lie-app ${sideOpen ? "side-open" : "side-closed"}`}>
      <aside className="lie-rail">
        <button
          className="lie-side-toggle"
          onClick={() => setSideOpen(false)}
          title="Hide controls"
          aria-label="Hide controls"
        >
          ‹
        </button>
        <nav className="lie-nav">
          <div className="lie-nav-group">main</div>
          {PAGES.map((entry) => (
            <button
              key={entry.key}
              aria-current={entry.key === current.key ? "page" : undefined}
              onClick={() => navigate(entry.key)}
            >
              {entry.label}
            </button>
          ))}
        </nav>

        <hr />
        <h3>Assumptions</h3>
        <div className="lie-field">
          <label>Preset</label>
          <select
            className="lie-select"
            value={app.presetName}
            onChange={(event) => app.setPresetName(event.target.value)}
          >
            <option value="(keep current)">(keep current)</option>
            {(app.bundle?.presetOrder ?? Object.keys(app.bundle?.presets ?? {})).map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </div>
        <ButtonRow>
          <Button onClick={() => app.applyPreset(app.presetName)} disabled={app.presetName === "(keep current)"}>
            Apply preset
          </Button>
        </ButtonRow>
        <div className="lie-caption">
          {`seed ${assumptions.seed} | ${assumptions.study_start} → ${assumptions.study_end}`}
          <br />
          {`${formatInt(assumptions.n_policies)} policies`}
        </div>

        <hr />
        <div className="lie-caption">Quick actions</div>
        <ButtonRow>
          <Button onClick={() => app.generate()} disabled={app.status.busy}>
            Generate now
          </Button>
          <Button onClick={app.clearDataset} disabled={app.status.busy}>
            Clear dataset
          </Button>
        </ButtonRow>
        {app.status.busy ? <Progress done={app.status.done} label={app.status.phase} /> : null}
        {app.status.message && app.status.phase !== "page" ? (
          <Notice kind={app.status.kind}>{app.status.message}</Notice>
        ) : null}
        {app.views ? <div className="lie-caption">Dataset: {app.viewsSource}</div> : null}
      </aside>

      <main className="lie-main">
        <div className="lie-block">
        <Page
          app={app}
          pageKey={current.key}
          navigate={navigate}
          pageLinks={PAGE_LINKS}
          pageTitle={title}
        />
        </div>
        <div className="lie-footer">
          Ported from the Streamlit dashboard of{" "}
          <code>Life_insurance_data_generator_new</code>. Everything — generation, A/E, benchmarks,
          lapse, reports — runs in this page; no server.
        </div>
      </main>
    </div>
    <button className="lie-side-opener" onClick={() => setSideOpen(true)}>☰ controls</button>
    <div className="lie-backdrop" onClick={() => setSideOpen(false)} />
    </>
  );
}

/** `require_views()` — the friendly stop notice instead of a blank page. */
export function RequireData({ app, children }) {
  if (!app.views) {
    return (
      <>
        <Notice kind="info">
          No dataset yet. Press **Generate now** in the sidebar, generate on the Data generation
          page, or load a saved store on Data loading.
        </Notice>
        {null}
      </>
    );
  }
  return children;
}

export default App;
