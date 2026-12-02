// config.js — the pages that shape the run: presets, assumptions editor, rate
// tables, lapse model.

import { useMemo, useRef, useState } from "react";
import { Caption, Button, ButtonRow, Columns, DataTable, DateField, EditableGrid, Expander, Guide, JsonBlock, Markdown, Metric, Notice, NumberField, Progress, SelectField, Tabs, TextField } from "../widgets.js";
import { PAGE_GUIDES } from "../guides.js";
import { BENEFITS, constants } from "../../core/constants.js";
import { toYaml } from "../../core/yaml.js";
import { makeFrame, nrow } from "../../core/frames.js";
import { lapseOutcomes } from "../../state.js";
import { DownloadButton } from "../widgets.js";

function GuideBox({ pageKey }) {
  const guide = PAGE_GUIDES[pageKey];
  return guide ? <Guide purpose={guide.purpose} steps={guide.steps} /> : null;
}

const PRESET_NOTES = {
  baseline: "Defaults: seed 42, no controls, lapse enabled.",
  covid: "Death shock x1.15 over 2020-2022.",
  mental_health_stress: "IP drift +0.05/yr since 2019; Mental Health recovery x1.5.",
  custom: "Commented template: every field at its default.",
  standard_mortality: "Layer B only: Death table ~10% lighter, calibration off (A/E != 1).",
};

// ----------------------------------------------------------------- presets

export function Presets({ app }) {
  const names = app.bundle?.presetOrder ?? Object.keys(app.bundle?.presets ?? {});
  const [selection, setSelection] = useState(names[0] ?? "baseline");
  const preset = app.bundle?.presets?.[selection];
  const summary = preset
    ? {
        seed: preset.seed,
        n_policies: preset.n_policies,
        targets: Object.fromEntries(BENEFITS.map((b) => [b, preset.targets?.[b]])),
        drift_segments: (preset.drift ?? []).length,
        volatility_segments: (preset.volatility ?? []).length,
        shocks: (preset.shocks ?? []).map((shock) => shock.name),
        ip_recovery_segments: (preset.ip_recovery ?? []).length,
        lapse: preset.lapse ? "enabled" : "disabled",
        expected_basis: preset.expected_basis,
      }
    : null;

  return (
    <>
      <h1>Presets</h1>
      <GuideBox pageKey="presets" />
      <Caption>Registered assumption files under `presets/` (see `experience list-presets`).</Caption>
      <SelectField label="Preset" value={selection} options={names} onChange={setSelection} />
      <Caption>{PRESET_NOTES[selection] ?? ""}</Caption>
      {summary ? <JsonBlock value={summary} /> : null}
      <Button
        primary
        onClick={() => {
          app.applyPreset(selection);
        }}
      >
        Use as session assumptions
      </Button>
    </>
  );
}

// ------------------------------------------------------- assumptions editor

const BENEFIT_OR_BLANK = ["", ...BENEFITS];
/** The diagnosis columns the recovery editor shows — `DiagnosisCategory` order,
 * read from the Layer-B recovery curves carried with the assumptions. */
const diagnosesOf = (assumptions) => Object.keys(assumptions?.base_rates?.base_recovery_curves?.IP ?? {});

function rowsFromSegments(segments, keys) {
  return (segments ?? []).map((segment) => {
    const row = {};
    for (const key of keys) {
      const source = segment[key] ?? segment.factors?.[key.replace(/__.*$/, "")];
      row[key] = source === undefined ? "" : source;
    }
    return { start_date: segment.start_date, end_date: segment.end_date, ...row };
  });
}

export function AssumptionsEditor({ app }) {
  const assumptions = app.assumptions;
  const diagnoses = diagnosesOf(assumptions);
  const [seed, setSeed] = useState(assumptions.seed);
  const [start, setStart] = useState(assumptions.study_start);
  const [end, setEnd] = useState(assumptions.study_end);
  const [nPolicies, setNPolicies] = useState(assumptions.n_policies);
  const [basis, setBasis] = useState(assumptions.expected_basis);
  const [targets, setTargets] = useState(Object.fromEntries(BENEFITS.map((b) => [b, assumptions.targets[b]])));

  const [drift, setDrift] = useState(() => (assumptions.drift ?? []).map((row) => ({ ...row })));
  const [volatility, setVolatility] = useState(() => (assumptions.volatility ?? []).map((row) => ({ ...row })));
  const [shocks, setShocks] = useState(() =>
    (assumptions.shocks ?? []).map((shock) => ({ name: shock.name, start_date: shock.start_date, end_date: shock.end_date, ...Object.fromEntries(BENEFITS.map((b) => [b, shock.factors?.[b] ?? 1.0])) })),
  );
  const [recovery, setRecovery] = useState(() =>
    (assumptions.ip_recovery ?? []).map((seg) => ({ start_date: seg.start_date, end_date: seg.end_date, ...Object.fromEntries(diagnoses.map((d) => [d, seg.factors?.[d] ?? 1.0])) })),
  );
  const yamlText = useMemo(() => toYaml(assumptions), [assumptions]);
  const [message, setMessage] = useState(null);
  const [loadPath, setLoadPath] = useState("");
  const fileRef = useRef(null);

  const notice = message ? <Notice kind={message.kind}>{message.text}</Notice> : null;
  const apply = (patch, label) => {
    app.patchAssumptions(patch);
    setMessage({ kind: "success", text: `${label} applied.` });
  };

  return (
    <>
      <h1>Assumptions editor</h1>
      <GuideBox pageKey="assumptions_editor" />
      {notice}

      <Expander title="Study & policies" open>
        <Columns columns={3}>
          <NumberField label="Seed" value={seed} step={1} onChange={setSeed} />
          <DateField label="Study start" value={start} onChange={setStart} />
          <DateField label="Study end" value={end} onChange={setEnd} />
        </Columns>
        <Columns columns={2}>
          <NumberField label="Number of policies" value={nPolicies} min={100} step={1000} onChange={setNPolicies} />
          <SelectField label="Expected basis" value={basis} options={["investigation", "auto_calibrate"]} onChange={setBasis} />
        </Columns>
        <Button onClick={() => apply({ seed: Math.trunc(seed), study_start: start, study_end: end, n_policies: Math.trunc(nPolicies), expected_basis: basis }, "Study settings")}>
          Apply study settings
        </Button>
      </Expander>

      <Expander title="Claim targets" open>
        <Columns columns={4}>
          {BENEFITS.map((benefit) => (
            <NumberField
              key={benefit}
              label={benefit}
              value={targets[benefit]}
              min={0}
              step={50}
              onChange={(value) => setTargets({ ...targets, [benefit]: value })}
            />
          ))}
        </Columns>
        <Button onClick={() => apply({ targets: Object.fromEntries(BENEFITS.map((b) => [b, Math.trunc(targets[b])])) }, "Targets")}>
          Apply targets
        </Button>
      </Expander>

      <Expander title={`Drift segments (${drift.length})`} open>
        <Caption>Rows can be added/removed in the table; blank benefit applies to all benefits.</Caption>
        <EditableGrid
          columns={["start_date", "end_date", "benefit", "slope_per_year"]}
          rows={drift}
          numberColumns={["slope_per_year"]}
          selectColumns={{ benefit: BENEFIT_OR_BLANK }}
          onChange={setDrift}
        />
        <Button onClick={() => apply({ drift: drift.filter(validWindow).map(toSegment(["slope_per_year"])) }, "Drift")}>Apply drift</Button>
      </Expander>

      <Expander title={`Volatility segments (${volatility.length})`} open>
        <EditableGrid
          columns={["start_date", "end_date", "benefit", "sigma"]}
          rows={volatility}
          numberColumns={["sigma"]}
          selectColumns={{ benefit: BENEFIT_OR_BLANK }}
          onChange={setVolatility}
        />
        <Button onClick={() => apply({ volatility: volatility.filter(validWindow).map(toSegment(["sigma"])) }, "Volatility")}>
          Apply volatility
        </Button>
      </Expander>

      <Expander title={`Shock segments (${shocks.length})`} open>
        <Caption>Factor 1.0 is neutral (ignored); use e.g. 1.15 for a 15% spike.</Caption>
        <EditableGrid
          columns={["name", "start_date", "end_date", ...BENEFITS]}
          rows={shocks}
          numberColumns={BENEFITS}
          onChange={setShocks}
        />
        <Button
          onClick={() => {
            const rows = shocks.filter((row) => String(row.name ?? "").trim() && validWindow(row));
            apply({ shocks: rows.map((row) => ({ name: String(row.name).trim(), start_date: row.start_date, end_date: row.end_date, factors: Object.fromEntries(BENEFITS.map((b) => [b, Number(row[b]) || 1.0])) })) }, "Shocks");
          }}
        >
          Apply shocks
        </Button>
      </Expander>

      <Expander title={`IP recovery segments (${recovery.length})`} open>
        <EditableGrid
          columns={["start_date", "end_date", ...diagnoses]}
          rows={recovery}
          numberColumns={diagnoses}
          onChange={setRecovery}
        />
        <Button
          onClick={() =>
            apply(
              {
                ip_recovery: recovery
                  .filter(validWindow)
                  .map((row) => ({ start_date: row.start_date, end_date: row.end_date, factors: Object.fromEntries(diagnoses.map((d) => [d, Number(row[d]) || 1.0])) })),
              },
              "IP recovery",
            )
          }
        >
          Apply IP recovery
        </Button>
      </Expander>

      <Expander title="File I/O">
        <Columns columns={2}>
          <div>
            <Caption>Load a YAML/JSON assumptions file (the repo’s `presets/*.yaml` work here).</Caption>
            <input
              type="file"
              ref={fileRef}
              accept=".yaml,.yml,.json"
              onChange={async (event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                try {
                  const { readAssumptionsFile } = await import("../../core/storeIO.js");
                  const loaded = await readAssumptionsFile(file);
                  app.setAssumptions(loaded);
                  setMessage({ kind: "success", text: `Loaded ${file.name}.` });
                } catch (error) {
                  setMessage({ kind: "error", text: `Could not load assumptions: ${error.message}` });
                }
              }}
            />
          </div>
          <div>
            <Caption>Save the current assumptions; the browser downloads the file.</Caption>
            <TextField label="Save to file" value={loadPath || "assumptions.yaml"} onChange={setLoadPath} />
            <DownloadButton
              label="Save file"
              filename={loadPath || "assumptions.yaml"}
              mime="text/yaml"
              data={yamlText}
            />
          </div>
        </Columns>
      </Expander>
    </>
  );
}

const validWindow = (row) => Boolean(row.start_date) && Boolean(row.end_date) && String(row.start_date) <= String(row.end_date);
const toSegment = (keys) => (row) => {
  const out = { start_date: row.start_date, end_date: row.end_date };
  if (row.benefit !== undefined) out.benefit = row.benefit || null;
  for (const key of keys) out[key] = Number(row[key]) || 0;
  return out;
};

// -------------------------------------------------------------- rate tables

function pivotAges(tables) {
  const ages = [...new Set(Object.values(tables ?? {}).flatMap((table) => Object.keys(table).map(Number)))].sort((a, b) => a - b);
  const rows = Object.entries(tables ?? {}).map(([benefit, table]) => {
    const row = { Benefit: benefit };
    for (const age of ages) row[String(age)] = table?.[age] ?? table?.[String(age)] ?? null;
    return row;
  });
  return rows;
}

export function RateTables({ app }) {
  const [tab, setTab] = useState("Layer A: generation basis");
  const assumptions = app.assumptions;
  const base = assumptions.base_rates ?? {};
  const act = assumptions.actuarial_assumptions ?? {};
  const diagnoses = diagnosesOf(assumptions);

  const curveFrame = (curves) => {
    const columns = ["Month", ...diagnoses.filter((d) => curves?.[d])];
    const data = { Month: Array.from({ length: 360 }, (_, index) => index) };
    for (const diagnosis of columns.slice(1)) data[diagnosis] = (curves[diagnosis] ?? []).slice(0, 360);
    return makeFrame(columns, data);
  };

  return (
    <>
      <h1>Rate tables</h1>
      <GuideBox pageKey="rate_tables" />
      <Tabs tabs={["Layer A: generation basis", "Layer B: actuarial assumptions"]} value={tab} onChange={setTab} />
      {tab.startsWith("Layer A") ? (
        <>
          <h3>Incidence rates per 1,000 exposed person-years</h3>
          <DataTable rows={pivotAges(base.incidence_age_tables)} columns={["Benefit", ...[...new Set(Object.values(base.incidence_age_tables ?? {}).flatMap((t) => Object.keys(t).map(Number)))].sort((a, b) => a - b).map(String)]} paginate={false} />
          <h3>Default rates (ages outside a table)</h3>
          <DataTable
            rows={BENEFITS.map((benefit) => ({ Benefit: benefit, Rate: base.incidence_default_rates?.[benefit] ?? null }))}
            columns={["Benefit", "Rate"]}
            paginate={false}
          />
          <Caption>Death has no default rate — its table is interpolated between ages instead.</Caption>
          <h3>Gender factors (female / male)</h3>
          <DataTable rows={BENEFITS.map((b) => ({ Benefit: b, Factor: base.gender_factors?.[b] ?? null }))} columns={["Benefit", "Factor"]} paginate={false} />
          <h3>Occupation classes</h3>
          <DataTable
            rows={Object.entries(base.occupation_classes ?? {}).map(([name, spec]) => ({
              Class: name,
              Weight: spec.weight,
              ...Object.fromEntries(BENEFITS.map((b) => [b, spec[`${b.toLowerCase()}_mult`]])),
            }))}
            columns={["Class", "Weight", ...BENEFITS]}
            paginate={false}
          />
          {base.base_recovery_curves?.IP ? (
            <>
              <h3>Base IP monthly recovery curves (by diagnosis)</h3>
              <DataTable frame={curveFrame(base.base_recovery_curves.IP)} />
            </>
          ) : null}
        </>
      ) : (
        <>
          <Caption>{`calibrate_to_target = ${act.calibrate_to_target}`}</Caption>
          <h3>Expected incidence rates per 1,000 exposed person-years</h3>
          <DataTable rows={pivotAges(act.expected_incidence_age_tables)} columns={["Benefit", ...[...new Set(Object.values(act.expected_incidence_age_tables ?? {}).flatMap((t) => Object.keys(t).map(Number)))].sort((a, b) => a - b).map(String)]} paginate={false} />
          <h3>Occupation multipliers</h3>
          <DataTable
            rows={Object.entries(act.occupation_multipliers ?? {}).map(([name, mults]) => ({ Class: name, ...Object.fromEntries(BENEFITS.map((b) => [b, mults[b]])) }))}
            columns={["Class", ...BENEFITS]}
            paginate={false}
          />
          {act.assumed_recovery_curves?.IP ? (
            <>
              <h3>Assumed IP monthly recovery curves (by diagnosis)</h3>
              <DataTable frame={curveFrame(act.assumed_recovery_curves.IP)} />
            </>
          ) : null}
          <Caption>{"Diagnosis categories: " + diagnoses.join(", ")}</Caption>
        </>
      )}
    </>
  );
}

// ------------------------------------------------------------------- lapse

export function LapseModel({ app }) {
  const assumptions = app.assumptions;
  const lapse = assumptions.lapse;
  if (!lapse) {
    return (
      <>
        <h1>Lapse model</h1>
        <GuideBox pageKey="lapse" />
        <Notice kind="warning">Lapse is disabled for the current assumptions.</Notice>
        <Button onClick={() => app.patchAssumptions({ lapse: app.bundle?.defaults?.lapse ?? null })}>
          Enable default lapse model
        </Button>
      </>
    );
  }

  const pairs = [
    ["Age", lapse.age_mult],
    ["Gender", lapse.gender_mult],
    ["Occupation bucket", lapse.occupation_mult],
    ["Smoker", lapse.smoker_mult],
    ["Channel", lapse.channel_mult],
    ["Super", lapse.super_mult],
    ["Premium type", lapse.premium_mult],
  ];
  const multiplierRows = pairs.flatMap(([label, mapping]) =>
    Object.entries(mapping ?? {}).map(([key, value]) => ({ Group: label, Key: key, Mult: value })),
  );
  const baseRows = Object.keys(lapse.base_rates_stepped ?? {}).map((key) => ({
    PolicyYear: key,
    Stepped: lapse.base_rates_stepped[key],
    Level: lapse.base_rates_level?.[key] ?? null,
  }));

  return (
    <>
      <h1>Lapse model</h1>
      <GuideBox pageKey="lapse" />
      <Columns columns={2}>
        <Metric label="Stepped floor" value={lapse.floors?.stepped} />
        <Metric label="Level floor" value={lapse.floors?.level} />
      </Columns>
      <h3>Base annual lapse rates</h3>
      <DataTable rows={baseRows} columns={["PolicyYear", "Stepped", "Level"]} paginate={false} />
      <h3>Multiplier maps</h3>
      <DataTable rows={multiplierRows} columns={["Group", "Key", "Mult"]} paginate={false} />
      <h3>Benefit multipliers</h3>
      <DataTable rows={BENEFITS.map((b) => ({ Benefit: b, Mult: lapse.benefit_mult?.[b] }))} columns={["Benefit", "Mult"]} paginate={false} />
      <ButtonRow>
        <Button onClick={() => app.patchAssumptions({ lapse: null })}>Disable lapse</Button>
        <Button onClick={() => app.patchAssumptions({ lapse: app.bundle?.defaults?.lapse ?? null })}>Reset lapse to default</Button>
      </ButtonRow>
      {app.views ? (
        <>
          <hr className="lie-divider" />
          <h3>Lapse outcomes in the current dataset</h3>
          <DataTable frame={lapseOutcomes(app.views.exposure)} paginate={false} />
        </>
      ) : null}
    </>
  );
}
