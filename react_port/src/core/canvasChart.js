// canvasChart.js — the PNG export renderer.
//
// Python writes report charts with matplotlib (`application/report.py`,
// `figsize=(8, 4.5)`, `dpi=120` → 960×540). The browser equivalent paints the
// same plot — line + markers, dashed reference line at 1.0, axis labels, legend
// and title — onto a canvas and exports it as a PNG data URL, so the report zip
// contains real images and no chart library is needed.

const PALETTE = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728"];

function niceTicks(lo, hi, count = 6) {
  if (!Number.isFinite(lo) || !Number.isFinite(hi) || lo === hi) return [lo || 0];
  const rough = (hi - lo) / count;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((c) => c >= rough) ?? 10 * magnitude;
  const ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) ticks.push(Number(v.toFixed(10)));
  return ticks;
}

const tickLabel = (value) =>
  Math.abs(value) >= 1000 ? value.toPrecision(3) : Number.isInteger(value) ? String(value) : value.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");

/**
 * Paint a matplotlib-style line chart and return its PNG data URL.
 * @param {object} spec {title, xLabel, yLabel, series: [{name, x, y}], refLine}
 * @param {object} [size] {width, height}
 */
export function paintLineChart(spec, size = {}) {
  const width = size.width ?? 960;
  const height = size.height ?? 540;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, width, height);

  const series = spec.series.filter((s) => (s.y ?? []).some((v) => Number.isFinite(v)));
  const values = series.flatMap((s) => s.y.filter(Number.isFinite));
  if (!values.length) {
    ctx.fillStyle = "#666";
    ctx.font = "16px sans-serif";
    ctx.fillText("No data", 40, 40);
    return canvas.toDataURL("image/png");
  }
  let lo = Math.min(...values);
  let hi = Math.max(...values);
  if (spec.refLine !== undefined) {
    lo = Math.min(lo, spec.refLine);
    hi = Math.max(hi, spec.refLine);
  }
  const span = hi - lo || 1;
  lo -= span * 0.08;
  hi += span * 0.08;

  const pad = { left: 78, right: 30, top: 58, bottom: 66 };
  const plotWidth = width - pad.left - pad.right;
  const plotHeight = height - pad.top - pad.bottom;
  const allX = series.flatMap((s) => s.x.map(Number));
  const xMin = Math.min(...allX);
  const xMax = Math.max(...allX);
  const xs = (value) => (xMax === xMin ? pad.left + plotWidth / 2 : pad.left + ((Number(value) - xMin) / (xMax - xMin)) * plotWidth);
  const ys = (value) => pad.top + plotHeight - ((value - lo) / (hi - lo)) * plotHeight;

  // frame + gridlines
  ctx.strokeStyle = "#b9b9b9";
  ctx.lineWidth = 1;
  ctx.strokeRect(pad.left, pad.top, plotWidth, plotHeight);
  ctx.font = "13px sans-serif";
  ctx.fillStyle = "#333";
  for (const tick of niceTicks(lo, hi, 6)) {
    const y = ys(tick);
    ctx.strokeStyle = "#e6e6e6";
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(pad.left + plotWidth, y);
    ctx.stroke();
    ctx.textAlign = "right";
    ctx.fillText(tickLabel(tick), pad.left - 8, y + 4);
  }
  const xTicks = niceTicks(xMin, xMax, 8);
  ctx.textAlign = "center";
  for (const tick of xTicks) {
    const x = xs(tick);
    ctx.strokeStyle = "#e6e6e6";
    ctx.beginPath();
    ctx.moveTo(x, pad.top);
    ctx.lineTo(x, pad.top + plotHeight);
    ctx.stroke();
    ctx.fillText(Number.isInteger(tick) ? String(tick) : tickLabel(tick), x, pad.top + plotHeight + 20);
  }

  // reference line (matplotlib: axhline(1.0, grey, '--'))
  if (spec.refLine !== undefined) {
    ctx.strokeStyle = "#808080";
    ctx.setLineDash([6, 4]);
    ctx.beginPath();
    ctx.moveTo(pad.left, ys(spec.refLine));
    ctx.lineTo(pad.left + plotWidth, ys(spec.refLine));
    ctx.stroke();
    ctx.setLineDash([]);
  }

  series.forEach((s, index) => {
    ctx.strokeStyle = PALETTE[index % PALETTE.length];
    ctx.fillStyle = PALETTE[index % PALETTE.length];
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    let started = false;
    s.x.forEach((xValue, point) => {
      const yValue = Number(s.y[point]);
      if (!Number.isFinite(yValue)) {
        started = false;
        return;
      }
      const x = xs(xValue);
      const y = ys(yValue);
      if (!started) {
        ctx.moveTo(x, y);
        started = true;
      } else ctx.lineTo(x, y);
    });
    ctx.stroke();
    s.x.forEach((xValue, point) => {
      const yValue = Number(s.y[point]);
      if (!Number.isFinite(yValue)) return;
      ctx.beginPath();
      ctx.arc(xs(xValue), ys(yValue), 3.4, 0, Math.PI * 2);
      ctx.fill();
    });
  });

  // labels
  ctx.fillStyle = "#111";
  ctx.font = "bold 17px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText(spec.title ?? "", width / 2, 30);
  ctx.font = "14px sans-serif";
  ctx.fillText(spec.xLabel ?? "", pad.left + plotWidth / 2, height - 18);
  ctx.save();
  ctx.translate(20, pad.top + plotHeight / 2);
  ctx.rotate(-Math.PI / 2);
  ctx.fillText(spec.yLabel ?? "", 0, 0);
  ctx.restore();

  // legend, top-right inside the axes like matplotlib's default
  if (series.length || spec.refLine !== undefined) {
    const labels = series.map((s) => s.name).filter(Boolean);
    ctx.font = "13px sans-serif";
    const boxWidth = Math.max(...labels.map((label) => ctx.measureText(label).width)) + 46;
    const boxHeight = labels.length * 20 + 12;
    ctx.fillStyle = "rgba(255,255,255,0.9)";
    ctx.strokeStyle = "#cccccc";
    ctx.fillRect(pad.left + plotWidth - boxWidth - 12, pad.top + 10, boxWidth, boxHeight);
    ctx.strokeRect(pad.left + plotWidth - boxWidth - 12, pad.top + 10, boxWidth, boxHeight);
    labels.forEach((label, index) => {
      const y = pad.top + 10 + 16 + index * 20;
      ctx.strokeStyle = PALETTE[index % PALETTE.length];
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(pad.left + plotWidth - boxWidth, y - 4);
      ctx.lineTo(pad.left + plotWidth - boxWidth + 24, y - 4);
      ctx.stroke();
      ctx.fillStyle = PALETTE[index % PALETTE.length];
      ctx.beginPath();
      ctx.arc(pad.left + plotWidth - boxWidth + 12, y - 4, 3, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#222";
      ctx.textAlign = "left";
      ctx.fillText(label, pad.left + plotWidth - boxWidth + 30, y);
    });
  }

  return canvas.toDataURL("image/png");
}
