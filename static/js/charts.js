// Minimal dependency-free chart rendering (bar + line via inline SVG).
// No CDN required - keeps the app fully self-contained for local + Render use.
"use strict";

function renderBarChart(containerId, dataObj, opts = {}) {
  const el = document.getElementById(containerId);
  if (!el) return;
  const entries = Object.entries(dataObj || {});
  if (!entries.length) { el.innerHTML = '<div class="empty-state"><div class="empty-icon">📊</div>No data yet.</div>'; return; }
  const max = Math.max(...entries.map(([, v]) => v), 1);
  const color = opts.color || "var(--accent)";
  el.innerHTML = entries.map(([label, value]) => {
    const pct = Math.max(4, Math.round((value / max) * 100));
    return `
      <div style="display:flex;align-items:center;gap:.6rem;margin-bottom:.55rem;">
        <div style="width:120px;font-size:.76rem;color:var(--text-muted);flex-shrink:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escapeHtml(label)}">${escapeHtml(label)}</div>
        <div style="flex:1;background:var(--bg);border-radius:6px;overflow:hidden;height:16px;">
          <div style="width:${pct}%;background:${color};height:100%;border-radius:6px;"></div>
        </div>
        <div style="width:32px;text-align:right;font-size:.78rem;font-weight:600;">${value}</div>
      </div>`;
  }).join("");
}

function renderLineChart(containerId, points, opts = {}) {
  const el = document.getElementById(containerId);
  if (!el) return;
  if (!points || points.length === 0) { el.innerHTML = '<div class="empty-state"><div class="empty-icon">📈</div>No activity yet.</div>'; return; }
  const width = 560, height = 160, pad = 28;
  const values = points.map((p) => p.count);
  const max = Math.max(...values, 1);
  const stepX = points.length > 1 ? (width - pad * 2) / (points.length - 1) : 0;
  const coords = points.map((p, i) => {
    const x = pad + i * stepX;
    const y = height - pad - (p.count / max) * (height - pad * 1.6);
    return [x, y];
  });
  const path = coords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const areaPath = `${path} L${coords[coords.length - 1][0].toFixed(1)},${height - pad} L${coords[0][0].toFixed(1)},${height - pad} Z`;
  const dots = coords.map(([x, y], i) =>
    `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3" fill="var(--accent)"><title>${escapeHtml(points[i].date)}: ${points[i].count}</title></circle>`
  ).join("");
  el.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;">
      <path d="${areaPath}" fill="var(--accent-soft)" stroke="none"></path>
      <path d="${path}" fill="none" stroke="var(--accent)" stroke-width="2"></path>
      ${dots}
    </svg>`;
}
