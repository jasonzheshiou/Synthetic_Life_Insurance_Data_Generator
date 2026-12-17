// dataops.js — the pages that move data in and out: generation, reports, loading.
//
// Python writes to folders on disk; a web page cannot, so every "output
// directory" field keeps its meaning (it names the archive the browser
// downloads) and every "written file" is offered as a preview plus a download.

import { useState } from "react";
import {
  Button,
  ButtonRow,
  Caption,
  Checkbox,
  DataTable,
  DownloadButton,
  Expander,
  Guide,
  ImageCard,
  JsonBlock,
  Notice,
  Progress,
  TextField,
} from "../widgets.js";
import { PAGE_GUIDES } from "../guides.js";
import { summaryFrame } from "../../state.js";
import { buildReport, buildStoreArchive } from "../../core/report.js";
import { FULL_STORE_FILE, fetchFullStore, storeToJson, readStoreFile } from "../../core/storeIO.js";
import { nrow } from "../../core/frames.js";

function GuideBox({ pageKey }) {
  const guide = PAGE_GUIDES[pageKey];
  return guide ? <Guide purpose={guide.purpose} steps={guide.steps} /> : null;
}

// ---------------------------------------------------------- data generation

export function DataGeneration({ app }) {
  const [quick, setQuick] = useState(app.assumptions.n_policies > 20000);
  const [storeName, setStoreName] = useState("artifacts/store");
  const [archive, setArchive] = useState(null);
  const [jsonStore, setJsonStore] = useState(null);
  const views = app.views;

  return (
    <>
      <h1>Data generation</h1>
      <GuideBox pageKey="data_generation" />
      <Caption>
        Runs the deterministic pipeline for the current assumptions (sidebar). Same seed implies
        identical output.
      </Caption>
      <Checkbox
        label="Quick run (20,000 policies instead of full size)"
        value={quick}
        onChange={setQuick}
        help="Small runs finish in seconds; ideal for exploring controls."
      />
      <Button primary disabled={app.status.busy} onClick={() => app.generate(quick ? { n_policies: 20000 } : {})}>
        Generate
      </Button>
      {app.status.busy ? <Progress done={app.status.done} label={app.status.phase} /> : null}

      {views ? (
        <>
          <h3>Summary</h3>
          <DataTable frame={summaryFrame(views.summary)} paginate={false} />
          <h3>Save store</h3>
          <Caption>
            Bundles the store (exposure + claim CSVs, benchmark CSVs and `metadata.json`) into a
            .zip your browser downloads, and offers the reloadable .json used by Data loading.
          </Caption>
          <TextField label="Output directory" value={storeName} onChange={setStoreName} help="Used as the archive name." />
          <ButtonRow>
            <Button
              onClick={() => {
                const built = buildStoreArchive(views, app.assumptions, app.presetName === "(keep current)" ? null : app.presetName);
                setArchive({ name: `${built.folder}.zip`, blob: built.zip() });
                setJsonStore({ name: `${built.folder}.json`, text: storeToJson(views) });
              }}
            >
              Save store
            </Button>
          </ButtonRow>
          {archive ? <DownloadButton label="Download .zip" filename={archive.name} data={archive.blob} mime="application/zip" /> : null}
          {jsonStore ? <DownloadButton label="Download .json (reloadable)" filename={jsonStore.name} data={jsonStore.text} mime="application/json" /> : null}
        </>
      ) : null}
    </>
  );
}

// ----------------------------------------------------------- headless reports

export function Reports({ app }) {
  const [quick, setQuick] = useState(true);
  const [reportName, setReportName] = useState("artifacts/report");
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);

  const run = async () => {
    setError(null);
    const built = await app.generate(quick ? { n_policies: 20000 } : {});
    const source = built ?? app.views;
    if (!source) {
      setError("Generation failed — no dataset to report on.");
      return;
    }
    const built_ = buildReport(source, app.assumptions, app.presetName === "(keep current)" ? null : app.presetName);
    setReport(built_);
  };

  const files = report?.files ?? [];

  return (
    <>
      <h1>Headless reports</h1>
      <GuideBox pageKey="reports" />
      <Caption>
        Re-runs the pipeline for the current assumptions and builds per-benefit A/E charts (PNG),
        A/E tables (CSV) and a summary JSON. The whole folder is zipped for download.
      </Caption>
      <TextField label="Output directory" value={reportName} onChange={setReportName} help="Used as the archive name." />
      <Checkbox label="Quick run (20,000 policies)" value={quick} onChange={setQuick} />
      <Expander title="Generate report now" open>
        <Button primary disabled={app.status.busy} onClick={run}>
          Generate report
        </Button>
        {app.status.busy ? <Progress done={app.status.done} label={app.status.phase} /> : null}
      </Expander>
      {error ? <Notice kind="error">{error}</Notice> : null}
      {report ? (
        <>
          <Notice kind="success">Report built in `{report.folder}` (in-memory).</Notice>
          <DownloadButton label="Download .zip" filename={`${report.folder}.zip`} data={report.zip()} mime="application/zip" />
          <h3>Files</h3>
          <DataTable rows={files.map((file) => ({ File: file.name }))} columns={["File"]} paginate={false} />
          {files
            .filter((file) => file.kind === "png")
            .map((file) => (
              <ImageCard key={file.name} src={file.dataUrl} caption={file.name} />
            ))}
          {files
            .filter((file) => file.kind === "json")
            .map((file) => (
              <div key={file.name}>
                <Caption>{file.name}</Caption>
                <JsonBlock value={file.value} />
              </div>
            ))}
          {files
            .filter((file) => file.kind === "csv")
            .map((file) => (
              <div key={file.name}>
                <Caption>{file.name}</Caption>
                <DataTable frame={file.frame} />
              </div>
            ))}
        </>
      ) : (
        <Notice kind="info">No report yet — generate one above.</Notice>
      )}
    </>
  );
}

// -------------------------------------------------------------- data loading

export function DataLoading({ app }) {
  const [path, setPath] = useState("artifacts/store");
  const [message, setMessage] = useState(null);
  const [remote, setRemote] = useState(null);
  const views = app.views;

  const loadFullStore = async () => {
    setRemote({ kind: "info", text: `Fetching ${FULL_STORE_FILE}…` });
    try {
      const built = await fetchFullStore(FULL_STORE_FILE, ({ phase, received, total }) => {
        const mb = (n) => `${(n / 1024 / 1024).toFixed(1)} MB`;
        const detail = phase === "download" ? `downloaded ${mb(received)}${total ? ` of ${mb(total)}` : ""}` : `${phase}ing…`;
        setRemote({ kind: "info", text: `Full store: ${detail}` });
      });
      app.adoptViews(built, `Loaded the full store (${nrow(built.exposure).toLocaleString("en-US")} policies)`);
      if (built.assumptions) app.setAssumptions(structuredClone(built.assumptions));
      setMessage({ kind: "success", text: `Loaded the full 250,000-policy store.` });
      setRemote(null);
    } catch (error) {
      setRemote({ kind: "warning", text: `Full store not available here: ${error.message}` });
    }
  };

  const load = async (file) => {
    if (!file) {
      setMessage({ kind: "warning", text: "Pick a store file first." });
      return;
    }
    try {
      const built = await readStoreFile(file);
      app.adoptViews(built, `Loaded store ${file.name}`);
      if (built.assumptions) app.setAssumptions(structuredClone(built.assumptions));
      setMessage({ kind: "success", text: `Loaded store from ${file.name}` });
    } catch (error) {
      setMessage({ kind: "error", text: `Could not load store: ${error.message}` });
    }
  };

  return (
    <>
      <h1>Data loading</h1>
      <GuideBox pageKey="data_loading" />
      <Caption>
        Loads a store previously written by `experience generate --out DIR` (or *Save store*). A
        browser cannot read a folder, so pick the `.json` store file that Data generation exported.
      </Caption>
      {message ? <Notice kind={message.kind}>{message.text}</Notice> : null}
      <h3>Full-size sample store</h3>
      <Caption>
        The page weighs ~0.4 MB: it ships no dataset and opens with a 20,000-policy
        sample it **generates itself** (seed 42 — same seed, same book). The complete
        **250,000-policy Python** run is published next to the page as
        `{FULL_STORE_FILE}` (**10.1 MB gzipped**) and is fetched only when you ask
        for it — that one is number-for-number identical to `experience generate`.
      </Caption>
      <ButtonRow>
        <Button primary onClick={loadFullStore}>Load the full 250,000-policy store</Button>
      </ButtonRow>
      {remote ? <Notice kind={remote.kind}>{remote.text}</Notice> : null}
      <TextField label="Store directory" value={path} onChange={setPath} help="Name shown for the loaded dataset." />
      <input
        type="file"
        accept=".json"
        onChange={(event) => load(event.target.files?.[0])}
      />
      {views ? (
        <>
          <h3>Loaded dataset</h3>
          <Caption>{app.viewsSource}</Caption>
          <DataTable frame={summaryFrame(views.summary)} paginate={false} />
          <Caption>
            {`${nrow(views.exposure).toLocaleString("en-US")} policies loaded.`}
          </Caption>
        </>
      ) : null}
    </>
  );
}
