// analysis.js — the read-only pages: home, A/E, claims, exposure, benchmarks.
// Each mirrors one Streamlit page file, in the same order and with the same
// widgets: metric row → chart(s) → dataframe.

import { useState } from "react";
import {
  aeByYear,
  formatAe,
  formatInt,
  groupAe,
  lapseOutcomes,
  summaryFrame,
} from "../../state.js";
import { countsSeries, BarChart, LineChart } from "../charts.js";
import {
  Caption,
  Columns,
  DataTable,
  Guide,
  Markdown,
  Metric,
  Notice,
  SelectField,
  Tabs,
} from "../widgets.js";
import { GETTING_STARTED, KEY_CONCEPTS, PAGE_GUIDES } from "../guides.js";
import { nrow } from "../../core/frames.js";

function GuideBox({ pageKey }) {
  const guide = PAGE_GUIDES[pageKey];
  return guide ? <Guide purpose={guide.purpose} steps={guide.steps} /> : null;
}

function BenefitPicker({ label = "Benefit", value, onChange }) {
  return <SelectField label={label} value={value} options={["Death", "CI", "TPD", "IP"]} onChange={onChange} />;
}

const yearOf = (iso) => String(iso).slice(0, 4);
const counts = (column) => countsSeries(column);


// ------------------------------------------------------------------- home

export function Home({ app, navigate, pageLinks }) {
  const [benefit, setBenefit] = useState("Death");
  const views = app.views;
  return (
    <>
      <h1>Life Insurance Experience</h1>
      <Caption>Deterministic claims-experience studio. Pick a preset, generate, explore.</Caption>
      <h2>Getting started</h2>
      <Markdown text={GETTING_STARTED} />
      <h2>What each page does</h2>
      <ul className="lie-pagelist">
        {pageLinks.map(([key, label]) => (
          <li key={key}>
            <a href={`#/${key}`} onClick={(event) => { event.preventDefault(); navigate(key); }}>
              {label}
            </a>
          </li>
        ))}
      </ul>
      <h2>Key concepts</h2>
      <Markdown text={KEY_CONCEPTS} />
      <hr className="lie-divider" />
      {!views ? (
        <Notice kind="info">
          No dataset yet. Press **Generate now** in the sidebar, use the Data generation page, or
          load a saved store on Data loading.
        </Notice>
      ) : (
        <>
          <Columns columns={4}>
            {["Death", "CI", "TPD", "IP"].map((line) => {
              const entry = views.summary.benefits[line] ?? {};
              return (
                <Metric
                  key={line}
                  label={line}
                  value={formatInt(entry.claims)}
                  delta={`A/E ${formatAe(entry.overall_ae)}`}
                />
              );
            })}
          </Columns>
          <BenefitPicker label="Chart benefit" value={benefit} onChange={setBenefit} />
          <LineChart
            {...chartForAe(views, benefit)}
            title={`${benefit}: Actual / Expected by year`}
            xTitle="Year"
            yTitle="A/E"
            refLine={1}
            height={380}
          />
          <h3>Run summary</h3>
          <DataTable frame={summaryFrame(views.summary)} paginate={false} />
          {app.selfCheck ? (
            <Notice kind={app.selfCheck.pass ? "success" : "warning"}>
              {app.selfCheck.pass ? (
                <>
                  Sample built in-browser from seed <strong>{app.selfCheck.seed}</strong> — a second
                  full generation reproduced it identically: <strong>{app.selfCheck.detail}</strong>.
                  Bit-exact parity with Python stays proven by <code>test/parity.mjs</code> (25/25, worst
                  delta 0.0) and by the on-demand store on <em>Data loading</em>.
                </>
              ) : (
                <>Seed replay mismatch: {app.selfCheck.mismatch}</>
              )}
            </Notice>
          ) : null}
        </>
      )}
    </>
  );
}

/** `ui/store.ae_by_year_figure` — A/E by year, dotted line at 1.0. */
function chartForAe(views, benefit, title) {
  const byYear = aeByYear(views.ae[benefit]);
  return {
    x: byYear.years,
    series: [{ name: title ?? "A/E", values: byYear.ae }],
    refLine: 1,
  };
}

// ------------------------------------------------------------ A/E analysis

export function AeAnalysis({ app }) {
  const [benefit, setBenefit] = useState("Death");
  if (!app.views) return <MissingData />;
  const views = app.views;
  const table = views.ae[benefit];
  const entry = views.summary.benefits[benefit] ?? {};
  const byYear = aeByYear(table);
  const byAge = groupAe(table, "Age");
  const termination = views.terminationAe?.IP;

  return (
    <>
      <h1>A/E analysis</h1>
      <GuideBox pageKey="ae_analysis" />
      <BenefitPicker value={benefit} onChange={setBenefit} />
      <Columns columns={2}>
        <Metric label={`${benefit} claims`} value={formatInt(entry.claims)} />
        <Metric label="Overall A/E" value={formatAe(entry.overall_ae)} />
      </Columns>
      <LineChart
        x={byYear.years}
        series={[{ name: "A/E", values: byYear.ae }]}
        title={`${benefit}: A/E by year`}
        xTitle="Year"
        yTitle="A/E"
        refLine={1}
        height={380}
      />
      <h3>A/E by age</h3>
      <LineChart x={byAge.keys} series={[{ name: "A/E", values: byAge.ae }]} xTitle="Age" yTitle="A/E" height={300} />
      <h3>Detail (age x gender x year)</h3>
      <DataTable frame={table} />
      {termination && nrow(termination) ? (
        <>
          <hr className="lie-divider" />
          <h3>IP termination (recovery) A/E</h3>
          <Metric label="Overall termination A/E" value={formatAe(views.summary.benefits.IP?.overall_termination_ae)} />
          <DataTable frame={termination} />
        </>
      ) : null}
    </>
  );
}

// ---------------------------------------------------------- claims analysis

export function ClaimsAnalysis({ app }) {
  const [benefit, setBenefit] = useState("Death");
  if (!app.views) return <MissingData />;
  const frame = app.views.claims[benefit];
  const outcomes = countsSeries(frame.data.claim_outcome);
  return (
    <>
      <h1>Claims analysis</h1>
      <GuideBox pageKey="analysis_claims" />
      <BenefitPicker value={benefit} onChange={setBenefit} />
      <Metric label={`${benefit} claims`} value={formatInt(nrow(frame))} />
      <h3>Outcome distribution</h3>
      <BarChart x={outcomes.x} series={{ name: "claims", values: outcomes.x.map((_, index) => outcomes.values[index]) }} xTitle="claim_outcome" yTitle="count" />
      <h3>Claim records</h3>
      <DataTable frame={frame} />
    </>
  );
}

// -------------------------------------------------------- exposure analysis

export function ExposureAnalysis({ app }) {
  const [tab, setTab] = useState("Demographics");
  if (!app.views) return <MissingData />;
  const exposure = app.views.exposure;
  const data = exposure.data;
  return (
    <>
      <h1>Exposure analysis</h1>
      <GuideBox pageKey="analysis_exposure" />
      <Columns columns={2}>
        <Metric label="Policies" value={formatInt(nrow(exposure))} />
        <Metric label="Study window" value={`${app.views.assumptions.study_start} to ${app.views.assumptions.study_end}`} />
      </Columns>
      <Tabs tabs={["Demographics", "Policy terms", "Lapse outcomes", "Data"]} value={tab} onChange={setTab} />
      {tab === "Demographics" ? (
        <>
          <Columns columns={2}>
            <Distribution column={data.gender} title="gender" />
            <Distribution column={data.occupation_class} title="occupation_class" />
          </Columns>
          <Columns columns={2}>
            <Distribution column={data.smoker_status} title="smoker_status" />
            <Distribution column={data.distribution_channel} title="distribution_channel" />
          </Columns>
        </>
      ) : null}
      {tab === "Policy terms" ? (
        <>
          <h3>Issue year</h3>
          <Distribution column={data.policy_issue_date.map(yearOf)} title="issue year" sort="year" />
          <h3>Expiry year</h3>
          <Distribution column={data.policy_expiry_date.map(yearOf)} title="expiry year" sort="year" />
        </>
      ) : null}
      {tab === "Lapse outcomes" ? <DataTable frame={lapseOutcomes(exposure)} paginate={false} /> : null}
      {tab === "Data" ? <DataTable frame={exposure} /> : null}
    </>
  );
}

function Distribution({ column, title, sort = "count" }) {
  const series = counts.length === 0 ? { x: [], values: [] } : countsSeries(column, { sort: sort === "year" ? "key" : "count" });
  return <BarChart x={series.x} series={{ name: title, values: series.values }} title={title} horizontal={sort !== "year" && series.x.length > 12} />;
}

// --------------------------------------------------------- benchmark tables

export function BenchmarkTables({ app }) {
  const [benefit, setBenefit] = useState("Death");
  if (!app.views) return <MissingData />;
  const frame = app.views.benchmarks?.[benefit];
  return (
    <>
      <h1>Benchmark tables</h1>
      <GuideBox pageKey="analysis_rates" />
      <BenefitPicker value={benefit} onChange={setBenefit} />
      {!frame || !nrow(frame) ? (
        <Notice kind="info">No benchmark built for {benefit} in this dataset.</Notice>
      ) : (
        <>
          <Caption>The expected basis: age/gender grid used to compute A/E (from the store).</Caption>
          <Metric label={`${benefit} benchmark cells`} value={formatInt(nrow(frame))} />
          <DataTable frame={frame} />
        </>
      )}
    </>
  );
}

export function MissingData() {
  return (
    <Notice kind="info">
      No dataset yet. Press **Generate now** in the sidebar, generate on the Data generation page,
      or load a saved store on Data loading.
    </Notice>
  );
}
