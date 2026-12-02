// widgets.jsx — the Streamlit widget equivalents used by every page.
//
// st.title/caption/markdown → plain elements, st.metric → <Metric>,
// st.dataframe → <DataTable>, st.data_editor → <EditableGrid>,
// st.columns → <Columns>, st.tabs → <Tabs>, st.expander → <Expander>,
// st.download_button → <DownloadButton>, st.progress → <Progress>.

import { useEffect, useId, useMemo, useState } from "react";
import { frameFromRows, toCsv } from "../core/frames.js";

export function Caption({ children }) {
  // st.caption(md=True): strings get the markdown-lite treatment, JSX passes through.
  const body = typeof children === "string" ? inline(children) : children;
  return <div className="lie-caption">{body}</div>;
}

/**
 * Minimal markdown for the copied page copy: headings, bold, italic, inline
 * code, ordered/unordered lists (with wrapped continuation lines) and quotes —
 * the exact feature set the Streamlit `st.markdown` strings use.
 */
export function Markdown({ text }) {
  const blocks = String(text)
    .trim()
    .split(/\n{2,}/)
    .map((block) => block.trim())
    .filter(Boolean);
  return (
    <div className="lie-markdown">
      {blocks.map((block, index) => {
        if (/^[-*] /.test(block)) return <ul key={index}>{listItems(block, /^[-*] /)}</ul>;
        if (/^\d+\. /.test(block)) return <ol key={index}>{listItems(block, /^\d+\. /)}</ol>;
        if (block.startsWith("> ")) return <blockquote key={index}>{inline(block.slice(2))}</blockquote>;
        if (block.startsWith("## ")) return <h2 key={index}>{inline(block.slice(3))}</h2>;
        if (block.startsWith("# ")) return <h1 key={index}>{inline(block.slice(2))}</h1>;
        return <p key={index}>{inline(block)}</p>;
      })}
    </div>
  );
}

/** Group continuation lines onto the item they continue, like markdown does. */
function listItems(block, marker) {
  const items = [];
  for (const line of block.split("\n")) {
    if (marker.test(line)) items.push(line.replace(marker, ""));
    else if (items.length) items[items.length - 1] += " " + line.trim();
    else items.push(line.trim());
  }
  return items.map((item, index) => <li key={index}>{inline(item)}</li>);
}

function inline(text) {
  const parts = String(text).split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g).filter(Boolean);
  return parts.map((part, index) => {
    if (part.startsWith("**")) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`")) return <code key={index}>{part.slice(1, -1)}</code>;
    if (part.startsWith("*") && part.length > 2) return <em key={index}>{part.slice(1, -1)}</em>;
    return <span key={index}>{part}</span>;
  });
}

/** Streamlit's `render_page_guide` box, verbatim text, open by default. */
export function Guide({ purpose, steps }) {
  return (
    <details className="lie-guide" open>
      <summary>💡 How to use this page</summary>
      <p style={{ margin: ".6rem 0 .3rem" }}>
        <strong>{purpose}</strong>
      </p>
      <ul>{(steps ?? []).map((step) => <li key={step}>{inline(step)}</li>)}</ul>
    </details>
  );
}

export function Notice({ kind = "info", children }) {
  // Strings keep the markdown-lite treatment (`**bold**`, `code`); real JSX
  // children are rendered as authored.
  const body = typeof children === "string" ? inline(children) : children;
  return <div className={`lie-notice ${kind}`}>{body}</div>;
}

export function Metric({ label, value, delta, direction }) {
  const cls = direction ?? (typeof delta === "string" && delta.trim().startsWith("-") ? "down" : "up");
  return (
    <div className="lie-metric">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {delta !== undefined && delta !== null ? <div className={`delta ${cls}`}>{delta}</div> : null}
    </div>
  );
}

export function Columns({ columns = 2, children }) {
  return <div className={`lie-columns cols-${columns}`}>{children}</div>;
}

export function Expander({ title, children, open = false }) {
  return (
    <details className="lie-expander" open={open}>
      <summary>{title}</summary>
      <div className="body">{children}</div>
    </details>
  );
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="lie-tabs" role="tablist">
      {tabs.map((tab) => (
        <button key={tab} role="tab" aria-selected={tab === value} onClick={() => onChange(tab)}>
          {tab}
        </button>
      ))}
    </div>
  );
}

/** `st.button` — plain and primary variants. */
export function Button({ children, onClick, primary = false, disabled = false, small = false }) {
  return (
    <button
      type="button"
      className={`lie-button${primary ? " primary" : ""}${small ? " small" : ""}`}
      onClick={onClick}
      disabled={disabled}
    >
      {children}
    </button>
  );
}

export function ButtonRow({ children }) {
  return <div className="lie-buttons">{children}</div>;
}

/** `st.number_input` with the same label-above layout. */
export function NumberField({ label, value, onChange, min, max, step = 1, help }) {
  const id = useId();
  return (
    <div className="lie-field">
      <label htmlFor={id}>{label}</label>
      <input id={id}
        className="lie-input"
        type="number"
        value={Number.isFinite(Number(value)) ? Number(value) : 0}
        min={min}
        max={max}
        step={step}
        onChange={(event) => {
          const next = event.target.value === "" ? 0 : Number(event.target.value);
          onChange(Number.isFinite(next) ? next : 0);
        }}
      />
      {help ? <span className="lie-help">{help}</span> : null}
    </div>
  );
}

export function DateField({ label, value, onChange, help }) {
  const id = useId();
  return (
    <div className="lie-field">
      <label htmlFor={id}>{label}</label>
      <input id={id} className="lie-input" type="date" value={String(value ?? "").slice(0, 10)} onChange={(event) => onChange(event.target.value)} />
      {help ? <span className="lie-help">{help}</span> : null}
    </div>
  );
}

export function SelectField({ label, value, options, onChange, help }) {
  const id = useId();
  return (
    <div className="lie-field">
      <label htmlFor={id}>{label}</label>
      <select id={id} className="lie-select" value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map((option) => (
          <option key={String(option)} value={String(option)}>
            {String(option)}
          </option>
        ))}
      </select>
      {help ? <span className="lie-help">{help}</span> : null}
    </div>
  );
}

export function TextField({ label, value, onChange, placeholder, help }) {
  const id = useId();
  return (
    <div className="lie-field">
      <label htmlFor={id}>{label}</label>
      <input id={id} className="lie-input" type="text" value={value ?? ""} placeholder={placeholder} onChange={(event) => onChange(event.target.value)} />
      {help ? <span className="lie-help">{help}</span> : null}
    </div>
  );
}

export function Checkbox({ label, value, onChange, help }) {
  return (
    <label className="lie-check">
      <input type="checkbox" checked={Boolean(value)} onChange={(event) => onChange(event.target.checked)} />
      <span>{label}</span>
      {help ? <span className="lie-help">{help}</span> : null}
    </label>
  );
}

export function Progress({ done, label }) {
  return (
    <>
      <div className="lie-spinner">
        <span>{label}</span>
      </div>
      <div className="lie-progress">
        <div style={{ width: `${Math.round(Math.min(1, Math.max(0, done)) * 100)}%` }} />
      </div>
    </>
  );
}

/** Format one cell the way Streamlit's dataframe viewer would. */
function formatCell(value, column) {
  if (value === null || value === undefined || value === "") return value === "" ? "" : "";
  if (typeof value === "boolean") return value ? "True" : "False";
  if (typeof value === "number") {
    if (Number.isInteger(value)) return String(value);
    return value.toFixed(6).replace(/0+$/, "").replace(/\.$/, ".0");
  }
  const text = String(value);
  if (column === "is_recovered" && (text === "true" || text === "false")) return text === "true" ? "True" : "False";
  return text;
}

/**
 * `st.dataframe`: scrollable, index column, type-aware formatting. Rows are
 * windowed (the frames can be 250 000 rows long) with a row-count control, so
 * the page stays interactive at full book size.
 */
export function DataTable({ frame, rows: rowObjects, columns, maxRows = 200, paginate = true }) {
  // Pages may hand over either a Frame or plain row objects (config-style tables).
  frame = frame ?? frameFromRows(columns ?? Object.keys(rowObjects?.[0] ?? {}), rowObjects ?? []);
  const total = frame ? frame.data[frame.columns[0]]?.length ?? 0 : 0;
  const [pageSize, setPageSize] = useState(maxRows);
  const [page, setPage] = useState(0);
  useEffect(() => setPage(0), [frame]);
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const current = Math.min(page, pages - 1);
  const start = current * pageSize;
  const rows = useMemo(() => {
    if (!frame) return [];
    const stop = Math.min(total, start + pageSize);
    const out = [];
    for (let i = start; i < stop; i += 1) out.push(i);
    return out;
  }, [frame, start, pageSize, total]);

  if (!frame) return null;
  if (!total) {
    return (
      <>
        <div className="lie-grid-wrap">
          <table className="lie-grid">
            <thead>
              <tr>
                <th />
                {frame.columns.map((column) => (
                  <th key={column}>{column}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>0</td>
                {frame.columns.map((column) => (
                  <td key={column} />
                ))}
              </tr>
            </tbody>
          </table>
        </div>
        <div className="lie-grid-meta">0 rows × {frame.columns.length} columns</div>
      </>
    );
  }

  return (
    <>
      <div className="lie-grid-wrap">
        <table className="lie-grid">
          <thead>
            <tr>
              <th />
              {frame.columns.map((column) => (
                <th key={column}>{column}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((index) => (
              <tr key={index}>
                <td>{index}</td>
                {frame.columns.map((column) => {
                  const value = frame.data[column][index];
                  const text = formatCell(value, column);
                  return (
                    <td key={column} className={typeof value === "number" ? "" : "text"} title={String(value ?? "")}>
                      {text}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="lie-grid-meta">
        {total.toLocaleString("en-US")} rows × {frame.columns.length} columns
        {paginate && pages > 1 ? (
          <>
            {" · page "}
            {current + 1} / {pages}{" "}
            <button className="lie-button small ghost" onClick={() => setPage(Math.max(0, current - 1))}>
              ‹
            </button>{" "}
            <button className="lie-button small ghost" onClick={() => setPage(Math.min(pages - 1, current + 1))}>
              ›
            </button>{" "}
            <select
              className="lie-input"
              style={{ width: "auto", display: "inline-block" }}
              value={pageSize}
              onChange={(event) => setPageSize(Number(event.target.value))}
            >
              {[50, 200, 1000, 5000].map((size) => (
                <option key={size} value={size}>
                  {size} rows
                </option>
              ))}
            </select>
          </>
        ) : null}
      </div>
    </>
  );
}

/**
 * `st.data_editor(num_rows="dynamic")` for the control segment tables: every
 * cell editable, rows added/removed, invalid rows reported by the page.
 */
export function EditableGrid({ columns, rows, onChange, numberColumns = [], selectColumns = {}, height }) {
  const setCell = (index, column, value) => {
    const next = rows.map((row, rowIndex) => (rowIndex === index ? { ...row, [column]: value } : row));
    onChange(next);
  };
  const addRow = () => {
    const blank = {};
    for (const column of columns) blank[column] = selectColumns[column] ? selectColumns[column][0] : column.includes("date") ? "" : column === "name" ? "" : 0;
    onChange([...rows, blank]);
  };
  const removeRow = (index) => onChange(rows.filter((_, rowIndex) => rowIndex !== index));

  return (
    <div className="lie-grid-wrap" style={{ maxHeight: height ?? 260 }}>
      <table className="lie-grid">
        <thead>
          <tr>
            <th>#</th>
            {columns.map((column) => (
              <th key={column}>{column}</th>
            ))}
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              <td>{index}</td>
              {columns.map((column) => {
                const value = row[column] ?? "";
                if (selectColumns[column]) {
                  return (
                    <td key={column}>
                      <select className="lie-cell-input" value={value} onChange={(event) => setCell(index, column, event.target.value)}>
                        <option value="">—</option>
                        {selectColumns[column].map((option) => (
                          <option key={option} value={option}>
                            {option}
                          </option>
                        ))}
                      </select>
                    </td>
                  );
                }
                if (column.includes("date")) {
                  return (
                    <td key={column}>
                      <input className="lie-cell-input" type="date" value={String(value).slice(0, 10)} onChange={(event) => setCell(index, column, event.target.value)} />
                    </td>
                  );
                }
                if (numberColumns.includes(column)) {
                  return (
                    <td key={column}>
                      <input
                        className="lie-cell-input"
                        type="number"
                        step="any"
                        value={value === "" ? "" : Number(value)}
                        onChange={(event) => setCell(index, column, event.target.value === "" ? "" : Number(event.target.value))}
                      />
                    </td>
                  );
                }
                return (
                  <td key={column}>
                    <input className="lie-cell-input" type="text" value={value} onChange={(event) => setCell(index, column, event.target.value)} />
                  </td>
                );
              })}
              <td>
                <button className="lie-button small ghost" onClick={() => removeRow(index)} title="Remove row">
                  ✕
                </button>
              </td>
            </tr>
          ))}
          {!rows.length ? (
            <tr>
              <td colSpan={columns.length + 2} style={{ textAlign: "left", color: "var(--lie-muted)" }}>
                No rows — add one below.
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
      <div style={{ padding: ".4rem .6rem" }}>
        <button className="lie-button small" onClick={addRow}>
          ＋ Add row
        </button>
      </div>
    </div>
  );
}

/** Trigger a browser download for text or bytes. */
export function DownloadButton({ filename, data, mime = "text/csv", label, disabled }) {
  // The blob URL is created at click time: a long-lived URL can be revoked by a
  // React re-render before the browser has finished pulling it (0-byte downloads).
  const trigger = () => {
    if (data === null || data === undefined) return;
    const blob = data instanceof Blob ? data : new Blob([data], { type: mime });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30_000);
  };
  return (
    <button className={`lie-button${disabled ? " disabled" : ""}`} onClick={trigger} disabled={disabled || data === null || data === undefined}>
      {label ?? `Download ${filename}`}
    </button>
  );
}

/** `st.json` block. */
export function JsonBlock({ value }) {
  return <pre className="lie-json">{JSON.stringify(value, null, 2)}</pre>;
}

/** `st.image` for the report PNG previews (data URLs from the canvas renderer). */
export function ImageCard({ src, caption }) {
  return (
    <div className="lie-thumb">
      <img src={src} alt={caption} />
      <div className="cap">{caption}</div>
    </div>
  );
}

export function CsvOf({ frame }) {
  return toCsv(frame);
}
