// frames.js — the column-oriented table shape shared by engine and UI.
//
// A Frame is `{ columns: string[], data: { [col]: Array } }`: column names in
// display order, one JS array per column, `data[col].length === row count`.
// Column arrays are what makes 250 000-row frames cheap: group-bys walk plain
// arrays, no per-row objects are allocated, and the UI can virtualise a column
// without touching the rest.

/** Build a frame from columns that already exist. */
export function makeFrame(columns, data = {}) {
  const out = {};
  for (const column of columns) out[column] = data[column] ?? [];
  return { columns: [...columns], data: out };
}

export function emptyFrame(columns) {
  const data = {};
  for (const column of columns) data[column] = [];
  return { columns: [...columns], data };
}

/** Frame from an array of row objects (missing keys become null). */
export function frameFromRows(columns, rows) {
  const data = {};
  for (const column of columns) data[column] = new Array(rows.length);
  for (let i = 0; i < rows.length; i += 1) {
    const row = rows[i];
    for (const column of columns) {
      const value = row?.[column];
      data[column][i] = value === undefined ? null : value;
    }
  }
  return { columns: [...columns], data };
}

export function nrow(frame) {
  if (!frame || !frame.columns.length) return 0;
  return frame.data[frame.columns[0]].length;
}

export function column(frame, name) {
  const values = frame?.data?.[name];
  return values ?? null;
}

export function hasColumn(frame, name) {
  return Boolean(frame && frame.data && frame.data[name] !== undefined);
}

/** Row `i` as a plain object (used by the UI for single-row work). */
export function rowAt(frame, i) {
  const row = {};
  for (const column of frame.columns) row[column] = frame.data[column][i];
  return row;
}

export function toRows(frame) {
  const out = new Array(nrow(frame));
  for (let i = 0; i < out.length; i += 1) out[i] = rowAt(frame, i);
  return out;
}

/** Keep the rows where `predicate(rowObject, i)` is truthy. */
export function filterFrame(frame, predicate) {
  const indexes = [];
  let i = 0;
  for (const column of frame.columns) void column;
  const count = nrow(frame);
  for (; i < count; i += 1) {
    if (predicate(rowAt(frame, i), i)) indexes.push(i);
  }
  return takeRows(frame, indexes);
}

/** Materialise a frame with only `indexes` (row numbers) kept. */
export function takeRows(frame, indexes) {
  const data = {};
  for (const column of frame.columns) {
    const source = frame.data[column];
    const out = new Array(indexes.length);
    for (let j = 0; j < indexes.length; j += 1) out[j] = source[indexes[j]];
    data[column] = out;
  }
  return { columns: [...frame.columns], data };
}

export function sliceFrame(frame, from, to) {
  const data = {};
  for (const column of frame.columns) data[column] = frame.data[column].slice(from, to);
  return { columns: [...frame.columns], data };
}

export function selectColumns(frame, columns) {
  return makeFrame(columns, frame.data);
}

export function concatFrames(frames) {
  const live = frames.filter((frame) => frame && nrow(frame) > 0);
  if (!live.length) return emptyFrame(frames[0]?.columns ?? []);
  const columns = live[0].columns;
  const data = {};
  for (const column of columns) {
    const total = live.reduce((sum, frame) => sum + nrow(frame), 0);
    const out = new Array(total);
    let offset = 0;
    for (const frame of live) {
      out.set(frame.data[column], offset);
      offset += nrow(frame);
    }
    data[column] = out;
  }
  return makeFrame(columns, data);
}

/** New frame = this frame plus derived columns: `{ name: (row, i) => value }`. */
export function derive(frame, specs) {
  const count = nrow(frame);
  const data = { ...frame.data };
  const columns = [...frame.columns];
  for (const [name, fn] of Object.entries(specs)) {
    const out = new Array(count);
    for (let i = 0; i < count; i += 1) out[i] = fn(rowAt(frame, i), i);
    data[name] = out;
    if (!columns.includes(name)) columns.push(name);
  }
  return { columns, data };
}

/**
 * Group-by with sum/count/mean/min/max/first aggregations.
 *
 * `aggs`: `{ outName: { op, col } }`; `op: 'count'` ignores `col`.
 * Returns a frame whose columns are `keys` then the aggregation outputs,
 * ordered by first appearance of each key (pandas' sort=False default).
 */
export function groupBy(frame, keys, aggs) {
  const specs = Object.entries(aggs);
  const keyColumns = keys.map((key) => frame.data[key]);
  const count = nrow(frame);
  const groups = new Map();
  const aggValues = specs.map(() => []);
  const groupRows = [];
  for (let i = 0; i < count; i += 1) {
    let composite = "";
    for (let k = 0; k < keys.length; k += 1) composite += `${keyColumns[k][i]}`;
    let slot = groups.get(composite);
    if (slot === undefined) {
      slot = groupRows.length;
      groups.set(composite, slot);
      const keyRow = [];
      for (let k = 0; k < keys.length; k += 1) keyRow.push(keyColumns[k][i]);
      groupRows.push(keyRow);
      for (const list of aggValues) list.push(0);
    }
    for (let s = 0; s < specs.length; s += 1) {
      const [, agg] = specs[s];
      if (agg.op === "count") aggValues[s][slot] += 1;
      else if (agg.op === "sum") aggValues[s][slot] += Number(agg.col[i]) || 0;
      else if (agg.op === "first") {
        if (aggValues[s][slot] === 0) aggValues[s][slot] = agg.col[i];
      } else if (agg.op === "max") aggValues[s][slot] = Math.max(aggValues[s][slot], Number(agg.col[i]));
      else if (agg.op === "min") aggValues[s][slot] = Math.min(aggValues[s][slot], Number(agg.col[i]));
      else if (agg.op === "any") aggValues[s][slot] = aggValues[s][slot] || Boolean(agg.col[i]);
    }
  }
  const data = {};
  keys.forEach((key, k) => {
    data[key] = groupRows.map((row) => row[k]);
  });
  specs.forEach(([name], s) => {
    data[name] = aggValues[s];
  });
  return { columns: [...keys, ...specs.map(([name]) => name)], data };
}

/** Column built up row by row during generation. */
export class ColumnBuilder {
  constructor() {
    this.values = [];
  }

  push(value) {
    this.values.push(value === undefined ? null : value);
    return this.values.length - 1;
  }

  get length() {
    return this.values.length;
  }
}

/** Value counts, like pandas' `value_counts()` (descending count by default). */
export function valueCounts(frame, name, order = "count") {
  const values = column(frame, name) ?? [];
  const counts = new Map();
  for (const value of values) {
    const key = value === null || value === undefined ? "(null)" : String(value);
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const entries = Array.from(counts, ([value, count]) => ({ value, count }));
  if (order === "value") entries.sort((a, b) => (a.value < b.value ? -1 : a.value > b.value ? 1 : 0));
  else entries.sort((a, b) => b.count - a.count || (a.value < b.value ? -1 : 1));
  return makeFrame(["value", "count"], { value: entries.map((e) => e.value), count: entries.map((e) => e.count) });
}

export function uniqueValues(frame, name) {
  const seen = new Set();
  for (const value of column(frame, name) ?? []) seen.add(value);
  return Array.from(seen);
}

/** Sort a frame by a comparator over row objects (stable in modern engines). */
export function sortFrame(frame, comparator) {
  const count = nrow(frame);
  const indexes = Array.from({ length: count }, (_, i) => i);
  indexes.sort((a, b) => comparator(rowAt(frame, a), rowAt(frame, b)));
  return takeRows(frame, indexes);
}

/** Sum of a numeric column (nulls treated as 0). */
export function sum(columnValues) {
  let total = 0;
  for (let i = 0; i < columnValues.length; i += 1) total += Number(columnValues[i]) || 0;
  return total;
}

// ---------------------------------------------------------------- CSV

const CSV_CELL = /[",\n]/;

function csvCell(value) {
  if (value === null || value === undefined) return "";
  const text = String(value);
  return CSV_CELL.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

/** CSV text, pandas-style (comma, \n, quoted when needed, empty for null). */
export function toCsv(frame) {
  const lines = [frame.columns.map(csvCell).join(",")];
  const count = nrow(frame);
  const cols = frame.columns.map((name) => frame.data[name]);
  for (let i = 0; i < count; i += 1) {
    const cells = new Array(cols.length);
    for (let c = 0; c < cols.length; c += 1) cells[c] = csvCell(cols[c][i]);
    lines.push(cells.join(","));
  }
  return `${lines.join("\n")}\n`;
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const INT_TEXT = /^-?\d+$/;
const FLOAT_TEXT = /^-?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/;

/** Guess a column's JS type from its first populated cells. */
export function inferType(values) {
  let sawBool = false;
  let sawInt = false;
  let sawFloat = false;
  let sawDate = false;
  let other = false;
  for (let i = 0; i < values.length && i < 500; i += 1) {
    const value = values[i];
    if (value === null || value === undefined || value === "") continue;
    const text = String(value);
    if (text === "True" || text === "False" || text === "true" || text === "false") sawBool = true;
    else if (ISO_DATE.test(text)) sawDate = true;
    else if (INT_TEXT.test(text)) sawInt = true;
    else if (FLOAT_TEXT.test(text)) sawFloat = true;
    else other = true;
    if (other) break;
  }
  if (other) return "string";
  if (sawBool) return "bool";
  if (sawDate) return "date";
  if (sawFloat) return "float";
  if (sawInt) return "int";
  return "string";
}

export function coerce(value, type) {
  if (value === "" || value === null || value === undefined) return null;
  if (type === "int") return Math.round(Number(value));
  if (type === "float") return Number(value);
  if (type === "bool") return value === "True" || value === "true" || value === true;
  return String(value);
}

/** Split CSV text into records, honouring quotes and embedded newlines. */
export function splitCsv(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          cell += '"';
          i += 1;
        } else quoted = false;
      } else cell += ch;
      continue;
    }
    if (ch === '"') quoted = true;
    else if (ch === ",") {
      row.push(cell);
      cell = "";
    } else if (ch === "\n") {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else if (ch !== "\r") cell += ch;
  }
  if (cell.length > 0 || row.length > 0) {
    row.push(cell);
    rows.push(row);
  }
  return rows.filter((record) => record.length > 1 || record[0] !== "");
}

/**
 * Parse CSV into a frame. `types` optionally pins column types
 * (`{ col: 'int'|'float'|'bool'|'date'|'string' }`); otherwise each column is
 * inferred, which is how a saved store is read back without a schema.
 */
export function parseCsv(text, types = {}) {
  const records = splitCsv(text);
  if (!records.length) return emptyFrame([]);
  const columns = records[0].map((name) => name.trim());
  const body = records.slice(1);
  const data = {};
  columns.forEach((name, c) => {
    const raw = body.map((record) => (record[c] === undefined || record[c] === "" ? null : record[c]));
    const type = types[name] ?? inferType(raw);
    data[name] = raw.map((value) => coerce(value, type));
  });
  return makeFrame(columns, data);
}

export default makeFrame;
