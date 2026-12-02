// report.js — the headless report, reproduced file-for-file in the browser.
//
// `application/report.py` writes 24 artifacts per run: for each benefit a full
// A/E CSV, an A/E-by-year CSV + PNG and an A/E-by-age-band×gender CSV + PNG, plus
// IP termination CSVs/PNG and `summary.json`. Same names, same columns, same
// aggregations — only the renderer changes (canvas instead of matplotlib) and the
// destination (a download instead of a folder on disk).

import { makeFrame, nrow, toCsv } from "./frames.js";
import { paintLineChart } from "./canvasChart.js";
import { createZip, dataUrlToBytes, outputFolderName } from "./zip.js";
import { BENEFITS } from "./constants.js";
import { overallAe, overallTerminationAe } from "./analysis.js";

/** Sum Actual/Expected grouped by one or more columns, in first-seen order. */
function groupSum(frame, keys) {
  const buckets = new Map();
  const data = frame.data;
  const rows = [];
  for (let index = 0; index < nrow(frame); index += 1) {
    const tuple = keys.map((key) => data[key][index]);
    const mapKey = tuple.join("\u0000");
    let entry = buckets.get(mapKey);
    if (!entry) {
      entry = { tuple, Actual: 0, Expected: 0 };
      buckets.set(mapKey, entry);
      rows.push(entry);
    }
    entry.Actual += Number(data.Actual[index]) || 0;
    entry.Expected += Number(data.Expected[index]) || 0;
  }
  return rows;
}

const ratio = (actual, expected) => (expected > 0 ? actual / expected : null);

/** `report.py:54-58` — A/E by study year. */
function byYearFrame(aeFrame) {
  const rows = groupSum(aeFrame, ["Year"]).sort((a, b) => a.tuple[0] - b.tuple[0]);
  return makeFrame(
    ["Year", "Actual", "Expected", "AE"],
    {
      Year: rows.map((row) => row.tuple[0]),
      Actual: rows.map((row) => row.Actual),
      Expected: rows.map((row) => row.Expected),
      AE: rows.map((row) => ratio(row.Actual, row.Expected)),
    },
  );
}

/** `report.py:79-83` — A/E by 5-year age band × gender. */
function byAgeGenderFrame(aeFrame) {
  const data = aeFrame.data;
  const banded = makeFrame(
    ["AgeBand", "Gender", "Actual", "Expected"],
    {
      AgeBand: Array.from(data.Age, (age) => Math.floor(age / 5) * 5),
      Gender: data.Gender,
      Actual: data.Actual,
      Expected: data.Expected,
    },
  );
  const rows = groupSum(banded, ["AgeBand", "Gender"]);
  const ordered = [...rows].sort((a, b) => a.tuple[0] - b.tuple[0] || String(a.tuple[1]).localeCompare(String(b.tuple[1])));
  return makeFrame(
    ["AgeBand", "Gender", "Actual", "Expected", "AE"],
    {
      AgeBand: ordered.map((row) => row.tuple[0]),
      Gender: ordered.map((row) => row.tuple[1]),
      Actual: ordered.map((row) => row.Actual),
      Expected: ordered.map((row) => row.Expected),
      AE: ordered.map((row) => ratio(row.Actual, row.Expected)),
    },
  );
}

/** `report.py:124-139` — termination A/E by duration month. */
function terminationByMonthFrame(termFrame) {
  const data = termFrame.data;
  const buckets = new Map();
  const months = [];
  for (let index = 0; index < nrow(termFrame); index += 1) {
    const month = data.DurationMonth[index];
    let entry = buckets.get(month);
    if (!entry) {
      entry = { month, Exposed: 0, Recovered: 0, ExpectedRecoveries: 0 };
      buckets.set(month, entry);
      months.push(entry);
    }
    entry.Exposed += Number(data.Exposed[index]) || 0;
    entry.Recovered += Number(data.Recovered[index]) || 0;
    entry.ExpectedRecoveries += (Number(data.Exposed[index]) || 0) * (Number(data.AssumedRate[index]) || 0);
  }
  months.sort((a, b) => a.month - b.month);
  return makeFrame(
    ["DurationMonth", "Exposed", "Recovered", "ExpectedRecoveries", "AE"],
    {
      DurationMonth: months.map((row) => row.month),
      Exposed: months.map((row) => row.Exposed),
      Recovered: months.map((row) => row.Recovered),
      ExpectedRecoveries: months.map((row) => row.ExpectedRecoveries),
      AE: months.map((row) => (row.ExpectedRecoveries > 0 ? row.Recovered / row.ExpectedRecoveries : null)),
    },
  );
}

/**
 * Build every report artifact for the active dataset.
 * @returns {{folder: string, entries: Array<{name: string, data: string|Uint8Array}>,
 *            pngs: Array<{name: string, dataUrl: string}>, summary: object,
 *            files: Array<{name: string, kind: string}>}}
 */
export function buildReport(views, assumptions, preset = null) {
  const folder = outputFolderName(assumptions, preset);
  const entries = [];
  const pngs = [];
  const files = [];
  const summary = { benefits: {} };
  const lower = (benefit) => benefit.toLowerCase();

  for (const benefit of BENEFITS) {
    const aeFrame = views.ae?.[benefit];
    if (!aeFrame || !nrow(aeFrame)) continue;

    entries.push({ name: `ae_${lower(benefit)}.csv`, data: toCsv(aeFrame) });
    files.push({ name: `ae_${lower(benefit)}.csv`, kind: "csv", frame: aeFrame });

    const yearly = byYearFrame(aeFrame);
    entries.push({ name: `ae_${lower(benefit)}_by_year.csv`, data: toCsv(yearly) });
    files.push({ name: `ae_${lower(benefit)}_by_year.csv`, kind: "csv", frame: yearly });
    const yearlyPng = paintLineChart({
      title: `${benefit}: Actual vs Expected over time`,
      xLabel: "Year",
      yLabel: "A/E ratio",
      refLine: 1.0,
      series: [{ name: `${benefit} A/E`, x: yearly.data.Year, y: yearly.data.AE }],
    });
    pngs.push({ name: `ae_${lower(benefit)}_by_year.png`, dataUrl: yearlyPng });
    entries.push({ name: `ae_${lower(benefit)}_by_year.png`, data: dataUrlToBytes(yearlyPng) });
    files.push({ name: `ae_${lower(benefit)}_by_year.png`, kind: "png", dataUrl: yearlyPng });

    const banded = byAgeGenderFrame(aeFrame);
    entries.push({ name: `ae_${lower(benefit)}_age_gender.csv`, data: toCsv(banded) });
    files.push({ name: `ae_${lower(benefit)}_age_gender.csv`, kind: "csv", frame: banded });
    const genderPng = paintLineChart({
      title: `${benefit}: A/E by age band and gender`,
      xLabel: "Attained age band (5-year)",
      yLabel: "A/E ratio",
      refLine: 1.0,
      width: 1080,
      series: ["Male", "Female"].map((gender) => {
        const indexes = banded.data.Gender.map((value, index) => (value === gender ? index : -1)).filter((index) => index >= 0);
        return {
          name: `${gender} A/E`,
          x: indexes.map((index) => banded.data.AgeBand[index]),
          y: indexes.map((index) => banded.data.AE[index]),
        };
      }),
    });
    pngs.push({ name: `ae_${lower(benefit)}_age_gender.png`, dataUrl: genderPng });
    entries.push({ name: `ae_${lower(benefit)}_age_gender.png`, data: dataUrlToBytes(genderPng) });
    files.push({ name: `ae_${lower(benefit)}_age_gender.png`, kind: "png", dataUrl: genderPng });

    summary.benefits[benefit] = {
      overall_ae: Number(overallAe(aeFrame).toFixed(4)),
      claims: views.claims?.[benefit] ? nrow(views.claims[benefit]) : 0,
    };
  }

  const term = views.terminationAe?.IP;
  if (term && nrow(term)) {
    entries.push({ name: "ae_ip_termination.csv", data: toCsv(term) });
    files.push({ name: "ae_ip_termination.csv", kind: "csv", frame: term });

    const byMonth = terminationByMonthFrame(term);
    entries.push({ name: "ae_ip_termination_by_month.csv", data: toCsv(byMonth) });
    files.push({ name: "ae_ip_termination_by_month.csv", kind: "csv", frame: byMonth });
    const monthPng = paintLineChart({
      title: "IP: observed vs assumed recovery rate by duration month",
      xLabel: "Claim duration month (0-based)",
      yLabel: "A/E ratio",
      refLine: 1.0,
      series: [{ name: "IP termination A/E", x: byMonth.data.DurationMonth, y: byMonth.data.AE }],
    });
    pngs.push({ name: "ae_ip_termination_by_month.png", dataUrl: monthPng });
    entries.push({ name: "ae_ip_termination_by_month.png", data: dataUrlToBytes(monthPng) });
    files.push({ name: "ae_ip_termination_by_month.png", kind: "png", dataUrl: monthPng });

    for (const benefit of BENEFITS) {
      if (summary.benefits[benefit]) summary.benefits[benefit].overall_termination_ae = Number(overallTerminationAe(term).toFixed(4));
    }
  }

  entries.push({ name: "summary.json", data: JSON.stringify(summary, null, 2) });
  files.push({ name: "summary.json", kind: "json", value: summary });

  return { folder, entries, pngs, summary, files, zip: () => createZip(entries) };
}

/** `io/storage.save_store` — the same files, delivered as a zip. */
export function buildStoreArchive(views, assumptions, preset = null) {
  const folder = outputFolderName(assumptions, preset);
  const benefitFile = { Death: "death_claims", CI: "ci_claims", TPD: "tpd_claims", IP: "ip_claims" };
  const entries = [{ name: "exposure.csv", data: toCsv(views.exposure) }];
  for (const benefit of BENEFITS) {
    const frame = views.claims?.[benefit];
    if (frame) entries.push({ name: `${benefitFile[benefit]}.csv`, data: toCsv(frame) });
    const benchmark = views.benchmarks?.[benefit];
    if (benchmark) entries.push({ name: `benchmarks/${benefit}.csv`, data: toCsv(benchmark) });
  }
  // Python's `save_store` writes {seed, fingerprint, assumptions}; the same keys
  // are carried here (plus what a browser run cannot infer) so a loaded store
  // self-describes whichever app wrote it.
  const metadata = {
    seed: (views.assumptions ?? assumptions ?? {}).seed ?? null,
    fingerprint: views.summary?.fingerprint ?? null,
    n_policies: nrow(views.exposure),
    generated_in: "browser (React port)",
    assumptions: views.assumptions ?? assumptions,
    summary: views.summary,
  };
  entries.push({ name: "metadata.json", data: JSON.stringify(metadata, null, 2) });
  return { folder, entries, zip: () => createZip(entries) };
}
