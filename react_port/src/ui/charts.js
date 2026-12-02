// charts.jsx — the plotly/st.chart replays, drawn as inline SVG.
//
// Streamlit's charts here are `st.line_chart`, `st.bar_chart` and one
// `go.Scatter` (A/E by year with a dotted reference line at 1.0). Same content,
// no plotting library: scales, ticks and paths are computed here so the whole
// app stays one dependency-light HTML file.

// Series colours are theme variables, so a theme switch restyles the
// already-drawn SVG without re-rendering it.
const PALETTE = ["var(--lie-s1)", "var(--lie-s2)", "var(--lie-s3)", "var(--lie-s4)", "var(--lie-s5)", "var(--lie-s6)"];

const fmt = (value) => {
  if (value === null || value === undefined || !Number.isFinite(value)) return "";
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (abs >= 10_000) return `${(value / 1000).toFixed(0)}k`;
  if (Number.isInteger(value)) return String(value);
  if (abs >= 100) return value.toFixed(0);
  if (abs >= 1) return value.toFixed(1);
  return value.toFixed(3);
};

/** Up to `count` readable tick values covering [lo, hi]. */
function niceTicks(lo, hi, count = 6) {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [0];
  if (lo === hi) return [lo];
  const span = hi - lo;
  const rough = span / Math.max(1, count);
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const candidates = [1, 2, 2.5, 5, 10].map((m) => m * magnitude);
  const step = candidates.find((candidate) => candidate >= rough) ?? candidates[candidates.length - 1];
  const ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) ticks.push(Number(v.toFixed(10)));
  return ticks;
}

function Frame({ width, height, title, xTitle, yTitle, children }) {
  const pad = { top: title ? 34 : 12, right: 16, bottom: xTitle ? 42 : 28, left: yTitle ? 52 : 44 };
  return (
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={title ?? "chart"} preserveAspectRatio="xMidYMid meet">
      {title ? <text className="chart-title" x={pad.left} y={18}>{title}</text> : null}
      {children({ pad, innerWidth: width - pad.left - pad.right, innerHeight: height - pad.top - pad.bottom })}
      {xTitle ? (
        <text className="axis-title" x={pad.left + (width - pad.left - pad.right) / 2} y={height - 6} textAnchor="middle">
          {xTitle}
        </text>
      ) : null}
      {yTitle ? (
        <text className="axis-title" transform={`translate(12 ${pad.top + (height - pad.top - pad.bottom) / 2}) rotate(-90)`} textAnchor="middle">
          {yTitle}
        </text>
      ) : null}
    </svg>
  );
}

/**
 * Line chart with optional reference line (`refLine`, e.g. A/E = 1.0) and
 * multiple series. Categorical x values are evenly spaced like Streamlit does
 * for non-numeric axes.
 */
export function LineChart({ x, series, title, xTitle, yTitle, refLine, height = 300, yFromZero = false }) {
  const lists = Array.isArray(series) ? series : [series];
  const values = lists.flatMap((s) => s.values.filter((v) => v !== null && v !== undefined && Number.isFinite(v)));
  if (!values.length) return <div className="lie-caption">No data to chart.</div>;
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  let lo = yFromZero ? Math.min(0, rawMin) : rawMin;
  let hi = rawMax;
  if (refLine !== undefined) {
    lo = Math.min(lo, refLine);
    hi = Math.max(hi, refLine);
  }
  if (lo === hi) {
    lo -= 1;
    hi += 1;
  }
  const padSpan = (hi - lo) * 0.06;
  lo -= padSpan;
  hi += padSpan;

  return (
    <div className="lie-chart">
      <Frame width={760} height={height} title={title} xTitle={xTitle} yTitle={yTitle}>
        {({ pad, innerWidth, innerHeight }) => {
          const xs = (index) =>
            x.length === 1 ? pad.left + innerWidth / 2 : pad.left + (index * innerWidth) / (x.length - 1);
          const ys = (value) => pad.top + innerHeight - ((value - lo) / (hi - lo)) * innerHeight;
          const ticks = niceTicks(lo, hi, 6);
          const xTicks = chooseXTicks(x);
          return (
            <g>
              <g className="grid">
                {ticks.map((t) => (
                  <line key={t} x1={pad.left} x2={pad.left + innerWidth} y1={ys(t)} y2={ys(t)} />
                ))}
              </g>
              <g className="axis">
                {ticks.map((t) => (
                  <text key={t} x={pad.left - 8} y={ys(t) + 3.5} textAnchor="end">{fmt(t)}</text>
                ))}
                {xTicks.map((index) => (
                  <text key={index} x={xs(index)} y={pad.top + innerHeight + 15} textAnchor="middle">
                    {x[index]}
                  </text>
                ))}
                <line x1={pad.left} x2={pad.left + innerWidth} y1={pad.top + innerHeight} y2={pad.top + innerHeight} />
              </g>
              {refLine !== undefined ? (
                <line className="ref-line" x1={pad.left} x2={pad.left + innerWidth} y1={ys(refLine)} y2={ys(refLine)} />
              ) : null}
              {lists.map((s, seriesIndex) => {
                const path = s.values
                  .map((value, index) =>
                    value === null || value === undefined || !Number.isFinite(value)
                      ? null
                      : `${index === 0 || isGap(s.values, index) ? "M" : "L"}${xs(index).toFixed(2)},${ys(value).toFixed(2)}`,
                  )
                  .filter(Boolean)
                  .join(" ");
                return (
                  <g key={s.name ?? seriesIndex}>
                    <path d={path} fill="none" strokeWidth={1.8} style={{ stroke: s.color ?? PALETTE[seriesIndex % PALETTE.length] }} />
                    {s.values.length <= 40
                      ? s.values.map((value, index) =>
                          Number.isFinite(value) ? (
                            <circle key={index} cx={xs(index)} cy={ys(value)} r={2.6} style={{ fill: s.color ?? PALETTE[seriesIndex % PALETTE.length] }} />
                          ) : null,
                        )
                      : null}
                  </g>
                );
              })}
            </g>
          );
        }}
      </Frame>
      {lists.length > 1 ? (
        <div className="lie-legend">{lists.map((s) => <span key={s.name}>{s.name}</span>)}</div>
      ) : null}
    </div>
  );
}

const isGap = (values, index) =>
  index === 0 || !Number.isFinite(values[index - 1]) || values[index - 1] === null;

/** At most ~10 evenly spaced x tick labels. */
function chooseXTicks(x) {
  const maxTicks = Math.min(x.length, 10);
  if (x.length <= maxTicks) return x.map((_, index) => index);
  const step = (x.length - 1) / (maxTicks - 1);
  return Array.from({ length: maxTicks }, (_, index) => Math.round(index * step));
}

/**
 * Bar chart. `groups` allows the grouped bars Streamlit renders from a
 * value_counts frame; categories go on the x axis.
 */
export function BarChart({ x, series, title, xTitle, yTitle, height = 300, horizontal = false }) {
  const lists = (Array.isArray(series) ? series : [series]).filter(Boolean);
  const values = lists.flatMap((s) => s.values.map(Number)).filter(Number.isFinite);
  if (!values.length) return <div className="lie-caption">No data to chart.</div>;
  const hi = Math.max(...values, 0);
  const lo = Math.min(...values, 0);

  if (horizontal) {
    return (
      <div className="lie-chart">
        <Frame width={760} height={Math.max(height, 40 + x.length * 26)} title={title} xTitle={xTitle} yTitle={yTitle}>
          {({ pad, innerWidth }) => {
            const scale = (value) => ((value - Math.min(lo, 0)) / (hi - Math.min(lo, 0) || 1)) * innerWidth;
            const rowHeight = Math.max(14, Math.min(26, 460 / x.length));
            return (
              <g>
                {x.map((label, index) => {
                  const y = pad.top + index * rowHeight;
                  return (
                    <g key={`${label}-${index}`}>
                      <text className="axis" x={pad.left - 8} y={y + rowHeight * 0.66} textAnchor="end" style={{ fontSize: 10 }}>
                        {String(label)}
                      </text>
                      {lists.map((s, sIndex) => (
                        <rect
                          key={sIndex}
                          className={`bar-${sIndex}`}
                          x={pad.left}
                          y={y + 2 + sIndex * ((rowHeight - 4) / lists.length)}
                          width={Math.max(1, scale(Number(s.values[index])))}
                          height={(rowHeight - 4) / lists.length}
                        />
                      ))}
                    </g>
                  );
                })}
              </g>
            );
          }}
        </Frame>
      </div>
    );
  }

  return (
    <div className="lie-chart">
      <Frame width={760} height={height} title={title} xTitle={xTitle} yTitle={yTitle}>
        {({ pad, innerWidth, innerHeight }) => {
          const bandWidth = innerWidth / x.length;
          const barWidth = Math.max(2, (bandWidth * 0.78) / lists.length);
          const ys = (value) => pad.top + innerHeight - ((value - Math.min(lo, 0)) / (hi - Math.min(lo, 0) || 1)) * innerHeight;
          const ticks = niceTicks(Math.min(lo, 0), hi, 5);
          const xTicks = chooseXTicks(x);
          return (
            <g>
              <g className="grid">
                {ticks.map((t) => (
                  <line key={t} x1={pad.left} x2={pad.left + innerWidth} y1={ys(t)} y2={ys(t)} />
                ))}
              </g>
              <g className="axis">
                {ticks.map((t) => (
                  <text key={t} x={pad.left - 8} y={ys(t) + 3.5} textAnchor="end">{fmt(t)}</text>
                ))}
                {xTicks.map((index) => (
                  <text key={index} x={pad.left + bandWidth * (index + 0.5)} y={pad.top + innerHeight + 15} textAnchor="middle" style={{ fontSize: x.length > 12 ? 8 : 10 }}>
                    {x[index]}
                  </text>
                ))}
                <line x1={pad.left} x2={pad.left + innerWidth} y1={ys(Math.max(0, lo))} y2={ys(Math.max(0, lo))} />
              </g>
              {x.map((_, index) =>
                lists.map((s, sIndex) => {
                  const value = Number(s.values[index]);
                  if (!Number.isFinite(value)) return null;
                  const x0 = pad.left + bandWidth * index + bandWidth * 0.11 + sIndex * barWidth;
                  const yTop = value >= 0 ? ys(value) : ys(0);
                  return (
                    <rect
                      key={`${index}-${sIndex}`}
                      className={`bar-${sIndex}`}
                      x={x0}
                      y={yTop}
                      width={barWidth}
                      height={Math.max(1, Math.abs(ys(value) - ys(0)))}
                    />
                  );
                }),
              )}
            </g>
          );
        }}
      </Frame>
      {lists.length > 1 ? <div className="lie-legend">{lists.map((s) => <span key={s.name}>{s.name}</span>)}</div> : null}
    </div>
  );
}

/** value_counts → {x, values} ready for BarChart, sorted by count desc. */
export function countsSeries(column, { sort = "count", limit = 40 } = {}) {
  const counts = new Map();
  for (const value of column) {
    const key = value === null || value === undefined || value === "" ? "—" : String(value);
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  let entries = [...counts.entries()];
  if (sort === "count") entries.sort((a, b) => b[1] - a[1]);
  else entries.sort((a, b) => (String(a[0]) < String(b[0]) ? -1 : 1));
  entries = entries.slice(0, limit);
  return { x: entries.map(([key]) => key), values: entries.map(([, count]) => count) };
}

/** Group counts by year (or any ordinal key) and sort ascending. */
export function yearSeries(column) {
  const counts = new Map();
  for (const value of column) {
    const key = String(value).slice(0, 4);
    if (!/^\d{4}$/.test(key)) continue;
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const keys = [...counts.keys()].sort();
  return { x: keys, values: keys.map((key) => counts.get(key)) };
}

export { PALETTE };
