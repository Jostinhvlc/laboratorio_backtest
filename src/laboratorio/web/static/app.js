/* ===== part_01_head.js ===== */
const state = {
  overview: null,
  selectedExpId: null,
  selectedExpData: null,
  chartMode: "equity",
  chartCategory: "all",
  activeSubtab: "summary",
  stressFilter: "all",
  dsFilters: { search: "", type: "all", market: "all", sort: "symbol" },
  drawer: { symbol: null, data: null, tab: "summary", loading: false, error: "" },
  wizard: freshWizardState(),
  confirmResolver: null,
  synPreview: null,
  synPreviewSeq: 0,
  synPreviewAbort: null,
  synPreviewTimer: null,
  synGenerating: false,
};

const GATE_LABELS = {
  min_trades: "Trades mín.",
  max_drawdown: "Max DD",
  coin_toss_p95: "Coin toss p95",
  pbo_limit: "PBO",
  dsr_limit: "DSR",
  wf_ratio: "WF OOS/IS",
  friction_2x: "Fricción 2x",
};

const MONTH_NAMES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];

const PRESETS = {
  fast: { ct: 200, mc: 200, wf: 3, purge: 2, embargo: 2 },
  standard: { ct: 1000, mc: 1000, wf: 5, purge: 5, embargo: 5 },
  strict: { ct: 3000, mc: 3000, wf: 8, purge: 10, embargo: 10 },
};

const WIZ_FIELDS = [
  ["timestamp", "Timestamp", true],
  ["open", "Open", true],
  ["high", "High", true],
  ["low", "Low", true],
  ["close", "Close", true],
  ["volume", "Volume", false],
];
const WIZ_REQUIRED = ["timestamp", "open", "high", "low", "close"];

const SVG = {
  ink1: "#edf1f7",
  ink2: "#a9b4c4",
  ink3: "#708096",
  ink4: "#4b5668",
  signal: "#4f9cf9",
  pass: "#2fbd85",
  fail: "#e25c67",
  warn: "#e0a64b",
  bm: "#94a3b8",
  synth: "#b49cff",
  grid: "rgba(255,255,255,0.075)",
  soft: "rgba(255,255,255,0.04)",
  track: "rgba(255,255,255,0.055)",
  box: "rgba(255,255,255,0.025)",
};

const SOURCE_LABELS = { local: "Local", synthetic: "Sintético", yahoo: "Yahoo" };

let _svgUid = 0;

function freshWizardState() {
  return {
    step: 1,
    file: null,
    market: "cripto",
    timezone: "UTC",
    adjusted: true,
    symbol: "",
    inspect: null,
    rawColumns: [],
    rawPreview: [],
    rawRows: 0,
    suggestedMap: {},
    mapping: {},
    inspectError: "",
    mapError: "",
    inspectLoading: false,
    ingestResult: null,
    ingestError: "",
    ingestLoading: false,
    dragOver: false,
  };
}

const isNum = (v) => v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v));
const fmtPct = (v, digits = 2) => (isNum(v) ? `${(Number(v) * 100).toFixed(digits)}%` : "—");
const fmtNum = (v, digits = 2) =>
  isNum(v) ? Number(v).toLocaleString("es-ES", { minimumFractionDigits: digits, maximumFractionDigits: digits }) : "—";
const fmtMoney = (v) =>
  isNum(v)
    ? Number(v).toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : "—";
const fmtInt = (v) => (isNum(v) ? Number(v).toLocaleString("es-ES", { maximumFractionDigits: 0 }) : "—");
const fmtSignedPctPoint = (v, digits = 2) =>
  isNum(v) ? `${Number(v) >= 0 ? "+" : ""}${Number(v).toFixed(digits)}%` : "—";
const fmtSignedMoney = (v) =>
  isNum(v) ? `${Number(v) >= 0 ? "+" : ""}${fmtMoney(v)}` : "—";
const fmtAxisNum = (v) => {
  if (!isNum(v)) return "—";
  const n = Number(v);
  const a = Math.abs(n);
  if (a >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (a >= 1e3) return `${(n / 1e3).toFixed(1)}k`;
  return String(Math.round(n));
};
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const sum = (arr) => arr.reduce((a, b) => a + b, 0);
const mean = (arr) => (arr.length ? sum(arr) / arr.length : null);
const truncate = (str, n = 22) => {
  const s = String(str ?? "");
  return s.length > n ? `${s.slice(0, Math.max(1, n - 1))}…` : s;
};
const fmtShortDate = (v) => String(v ?? "").slice(0, 10);
const safeArr = (v) => (Array.isArray(v) ? v : []);

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.style.borderColor = isError ? "rgba(226,92,103,0.45)" : "rgba(79,156,249,0.4)";
  el.hidden = false;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    el.hidden = true;
  }, 4200);
}

function switchView(viewName) {
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === viewName);
  });
  document.querySelectorAll(".view").forEach((v) => {
    v.classList.toggle("active", v.id === `view-${viewName}`);
  });
}

function switchSubtab(subtabName) {
  state.activeSubtab = subtabName;
  document.querySelectorAll(".subtab").forEach((b) => {
    const active = b.dataset.subtab === subtabName;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".subtab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `subtab-${subtabName}`);
  });
}

function setLinkDisabled(el, disabled, href = "#", downloadName = null) {
  if (disabled) {
    el.setAttribute("href", "#");
    el.removeAttribute("download");
    el.classList.add("is-disabled");
    el.setAttribute("aria-disabled", "true");
    el.setAttribute("tabindex", "-1");
  } else {
    el.setAttribute("href", href);
    if (downloadName) el.setAttribute("download", downloadName);
    el.classList.remove("is-disabled");
    el.removeAttribute("aria-disabled");
    el.removeAttribute("tabindex");
  }
}

async function apiGet(url) {
  const res = await fetch(url);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Error de red");
  }
  return res.json();
}

function niceTicks(min, max, target = 4) {
  const lo = Number(min);
  const hi = Number(max);
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [0];
  if (Math.abs(hi - lo) < 1e-12) return [lo];
  const raw = (hi - lo) / Math.max(1, target);
  const mag = Math.pow(10, Math.floor(Math.log10(Math.abs(raw))));
  const norm = raw / mag;
  const step = (norm >= 5 ? 10 : norm >= 2 ? 5 : norm >= 1 ? 2 : 1) * mag;
  const start = Math.ceil(lo / step - 1e-9) * step;
  const ticks = [];
  for (let v = start; v <= hi + step * 1e-6; v += step) {
    ticks.push(Number(v.toFixed(10)));
    if (ticks.length > 20) break;
  }
  return ticks.length ? ticks : [lo, hi];
}

function svgEmptyChart(message, width = 560, height = 330, sub = "") {
  return `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(message)}">
    <rect x="0.5" y="0.5" width="${width - 1}" height="${height - 1}" rx="10" fill="none" stroke="rgba(255,255,255,0.055)"/>
    <text x="${width / 2}" y="${height / 2 - (sub ? 6 : 0)}" text-anchor="middle" fill="#708096" font-size="12.5">${escapeHtml(message)}</text>
    ${sub ? `<text x="${width / 2}" y="${height / 2 + 15}" text-anchor="middle" fill="#4b5668" font-size="10.5">${escapeHtml(sub)}</text>` : ""}
  </svg>`;
}

function sparklineSvg(values, opts = {}) {
  const vals = safeArr(values).filter(isNum).map(Number);
  const width = opts.width || 240;
  const height = opts.height || 64;
  const stroke = opts.color || SVG.signal;
  const padX = 3;
  const padY = 7;
  if (vals.length < 2) {
    return `<svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" aria-hidden="true">
      <line x1="${padX}" y1="${height / 2}" x2="${width - padX}" y2="${height / 2}" stroke="rgba(255,255,255,0.12)" stroke-dasharray="3,4"/>
      <text x="${width / 2}" y="${height / 2 + 3.5}" text-anchor="middle" fill="${SVG.ink4}" font-size="9.5">sin serie</text>
    </svg>`;
  }
  const minV = Math.min(...vals);
  const maxV = Math.max(...vals);
  const span = Math.max(maxV - minV, 1e-9);
  const xOf = (i) => padX + (i / (vals.length - 1)) * (width - padX * 2);
  const yOf = (v) => padY + (1 - (v - minV) / span) * (height - padY * 2);
  const line = vals.map((v, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(2)},${yOf(v).toFixed(2)}`).join(" ");
  const area = `${line} L${xOf(vals.length - 1).toFixed(2)},${height - padX} L${xOf(0).toFixed(2)},${height - padX} Z`;
  const gid = `spark-grad-${++_svgUid}`;
  const useArea = opts.area !== false;
  return `<svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" aria-hidden="true">
    <defs>
      <linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${stroke}" stop-opacity="0.24"/>
        <stop offset="100%" stop-color="${stroke}" stop-opacity="0"/>
      </linearGradient>
    </defs>
    ${useArea ? `<path d="${area}" fill="url(#${gid})"/>` : ""}
    <path d="${line}" fill="none" stroke="${stroke}" stroke-width="${opts.strokeWidth || 1.6}" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>
    <circle cx="${xOf(vals.length - 1).toFixed(2)}" cy="${yOf(vals[vals.length - 1]).toFixed(2)}" r="2.1" fill="${stroke}"/>
  </svg>`;
}

function coverageStripHtml(strip) {
  const arr = safeArr(strip);
  if (!arr.length) return "";
  return `<div class="ds-coverage" aria-hidden="true">${arr
    .map((v) => `<i class="${v === 2 ? "full" : v === 1 ? "partial" : "empty"}"></i>`)
    .join("")}</div>`;
}

function sourceTypeOf(d) {
  const s = String(d?.source_type || "local").toLowerCase();
  return SOURCE_LABELS[s] ? s : "local";
}

/* ===== old_equity_heatmap.js ===== */
function renderInteractiveEquityChart(series) {
  const wrap = document.getElementById("svg-equity-wrap");
  const readout = document.getElementById("svg-readout");
  const bmLegend = document.getElementById("legend-bm");
  if (!series || series.length < 2) {
    wrap.innerHTML = `<div style="padding:20px;color:var(--ink-3)">Sin serie de equity disponible.</div>`;
    readout.textContent = "—";
    if (bmLegend) bmLegend.hidden = true;
    return;
  }

  const isPct = state.chartMode === "pct";
  const hasBm = series.some((d) => d.benchmark_equity !== undefined && d.benchmark_equity !== null);
  if (bmLegend) bmLegend.hidden = !hasBm;

  const valOf = (d) => (isPct ? d.ret_pct : d.equity);
  const bmValOf = (d) => (isPct ? d.benchmark_ret_pct : d.benchmark_equity);
  const baseline = isPct ? 0 : series[0].equity;

  const W = 980;
  const H_EQ = 215;
  const H_DD = 74;
  const GAP = 20;
  const H = H_EQ + GAP + H_DD + 24;
  const PAD_L = 62;
  const PAD_R = 16;
  const PAD_T = 14;
  const plotW = W - PAD_L - PAD_R;

  const allVals = series.map(valOf);
  if (hasBm) {
    series.forEach((d) => {
      const bv = bmValOf(d);
      if (bv !== undefined && bv !== null) allVals.push(bv);
    });
  }
  allVals.push(baseline);

  const minVal = Math.min(...allVals);
  const maxVal = Math.max(...allVals);
  const range = Math.max(maxVal - minVal, 1e-6);
  const minDd = Math.min(Math.min(...series.map((d) => d.drawdown)), -1);

  const xOf = (i) => PAD_L + (i / (series.length - 1)) * plotW;
  const yEq = (v) => PAD_T + H_EQ - ((v - minVal) / range) * H_EQ;
  const yDdTop = PAD_T + H_EQ + GAP;
  const yDd = (v) => yDdTop + (v / minDd) * H_DD;

  const fmtAxis = (v) => (isPct ? `${v.toFixed(1)}%` : Math.round(v).toLocaleString("es-ES"));
  const fmtRead = (d) => {
    const base = isPct ? `${d.ret_pct >= 0 ? "+" : ""}${d.ret_pct.toFixed(2)}%` : fmtMoney(d.equity);
    const bmPart = hasBm
      ? `  |  BM ${isPct ? `${d.benchmark_ret_pct >= 0 ? "+" : ""}${d.benchmark_ret_pct.toFixed(2)}%` : fmtMoney(d.benchmark_equity)}`
      : "";
    return `${d.t}  |  Est ${base}${bmPart}  |  DD ${d.drawdown.toFixed(2)}%  |  Exp ${d.exposure.toFixed(1)}%`;
  };

  const eqLine = series
    .map((d, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yEq(valOf(d)).toFixed(1)}`)
    .join(" ");
  const eqArea = `${eqLine} L${xOf(series.length - 1).toFixed(1)},${(PAD_T + H_EQ).toFixed(1)} L${PAD_L},${(PAD_T + H_EQ).toFixed(1)} Z`;

  const bmLine = hasBm
    ? series
        .map((d, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yEq(bmValOf(d)).toFixed(1)}`)
        .join(" ")
    : "";

  const ddLine = series
    .map((d, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yDd(d.drawdown).toFixed(1)}`)
    .join(" ");
  const ddArea = `M${PAD_L},${yDdTop} ` +
    series.map((d, i) => `L${xOf(i).toFixed(1)},${yDd(d.drawdown).toFixed(1)}`).join(" ") +
    ` L${xOf(series.length - 1).toFixed(1)},${yDdTop} Z`;

  const baseLineY = yEq(baseline);
  const last = series[series.length - 1];
  readout.textContent = fmtRead(last);

  wrap.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" id="equity-svg" role="img" aria-label="Equity, Benchmark y Drawdown">
      <defs>
        <linearGradient id="eqGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#4f9cf9" stop-opacity="0.22"/>
          <stop offset="100%" stop-color="#4f9cf9" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <line x1="${PAD_L}" y1="${PAD_T}" x2="${W - PAD_R}" y2="${PAD_T}" stroke="rgba(255,255,255,0.055)" />
      <line x1="${PAD_L}" y1="${PAD_T + H_EQ / 2}" x2="${W - PAD_R}" y2="${PAD_T + H_EQ / 2}" stroke="rgba(255,255,255,0.04)" stroke-dasharray="3,4" />
      <line x1="${PAD_L}" y1="${baseLineY.toFixed(1)}" x2="${W - PAD_R}" y2="${baseLineY.toFixed(1)}" stroke="rgba(255,255,255,0.14)" stroke-dasharray="2,4" />
      <line x1="${PAD_L}" y1="${PAD_T + H_EQ}" x2="${W - PAD_R}" y2="${PAD_T + H_EQ}" stroke="rgba(255,255,255,0.08)" />
      <text x="${PAD_L - 8}" y="${PAD_T + 8}" text-anchor="end" fill="#708096" font-size="10" font-family="'Geist Mono', Consolas, monospace">${fmtAxis(maxVal)}</text>
      <text x="${PAD_L - 8}" y="${PAD_T + H_EQ}" text-anchor="end" fill="#708096" font-size="10" font-family="'Geist Mono', Consolas, monospace">${fmtAxis(minVal)}</text>
      <path d="${eqArea}" fill="url(#eqGrad)" />
      ${hasBm ? `<path d="${bmLine}" fill="none" stroke="#94a3b8" stroke-width="1.35" stroke-dasharray="5,4" opacity="0.82" />` : ""}
      <path d="${eqLine}" fill="none" stroke="#4f9cf9" stroke-width="1.85" />

      <line x1="${PAD_L}" y1="${yDdTop}" x2="${W - PAD_R}" y2="${yDdTop}" stroke="rgba(255,255,255,0.08)" />
      <text x="${PAD_L - 8}" y="${yDdTop + 8}" text-anchor="end" fill="#708096" font-size="10" font-family="'Geist Mono', Consolas, monospace">0%</text>
      <text x="${PAD_L - 8}" y="${yDdTop + H_DD}" text-anchor="end" fill="#708096" font-size="10" font-family="'Geist Mono', Consolas, monospace">${minDd.toFixed(0)}%</text>
      <path d="${ddArea}" fill="rgba(226,92,103,0.22)" />
      <path d="${ddLine}" fill="none" stroke="#e25c67" stroke-width="1.15" />

      <text x="${PAD_L}" y="${H - 4}" fill="#708096" font-size="10" font-family="'Geist Mono', Consolas, monospace">${series[0].t}</text>
      <text x="${W - PAD_R}" y="${H - 4}" text-anchor="end" fill="#708096" font-size="10" font-family="'Geist Mono', Consolas, monospace">${last.t}</text>

      <line id="svg-hover-line" x1="0" y1="${PAD_T}" x2="0" y2="${yDdTop + H_DD}" stroke="rgba(255,255,255,0.28)" stroke-dasharray="3,3" visibility="hidden" />
      <circle id="svg-hover-dot" cx="0" cy="0" r="3.6" fill="#4f9cf9" stroke="#080b0f" stroke-width="1.5" visibility="hidden" />
      ${hasBm ? `<circle id="svg-hover-bm" cx="0" cy="0" r="3" fill="#94a3b8" stroke="#080b0f" stroke-width="1.3" visibility="hidden" />` : ""}
      <rect x="${PAD_L}" y="${PAD_T}" width="${plotW}" height="${yDdTop + H_DD - PAD_T}" fill="transparent" id="svg-hit" />
    </svg>
  `;

  const svg = document.getElementById("equity-svg");
  const hit = document.getElementById("svg-hit");
  const line = document.getElementById("svg-hover-line");
  const dot = document.getElementById("svg-hover-dot");
  const bmDot = document.getElementById("svg-hover-bm");

  hit.addEventListener("mousemove", (ev) => {
    const rect = svg.getBoundingClientRect();
    const xSvg = ((ev.clientX - rect.left) / rect.width) * W;
    const ratio = Math.max(0, Math.min(1, (xSvg - PAD_L) / plotW));
    const idx = Math.round(ratio * (series.length - 1));
    const d = series[idx];
    const cx = xOf(idx);
    line.setAttribute("x1", cx);
    line.setAttribute("x2", cx);
    line.setAttribute("visibility", "visible");
    dot.setAttribute("cx", cx);
    dot.setAttribute("cy", yEq(valOf(d)));
    dot.setAttribute("visibility", "visible");
    if (bmDot) {
      bmDot.setAttribute("cx", cx);
      bmDot.setAttribute("cy", yEq(bmValOf(d)));
      bmDot.setAttribute("visibility", "visible");
    }
    readout.textContent = fmtRead(d);
  });

  hit.addEventListener("mouseleave", () => {
    line.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
    if (bmDot) bmDot.setAttribute("visibility", "hidden");
    readout.textContent = fmtRead(last);
  });
}

function renderMonthlyHeatmap(rows) {
  const wrap = document.getElementById("monthly-heatmap-wrap");
  if (!rows || !rows.length) {
    wrap.innerHTML = `<div style="padding:12px;color:var(--ink-3)">Sin retornos mensuales suficientes.</div>`;
    return;
  }

  const allVals = [];
  rows.forEach((r) => {
    r.months.forEach((v) => {
      if (v !== null && v !== undefined) allVals.push(Math.abs(v));
    });
  });
  const scaleMax = Math.max(...allVals, 4);

  const cellStyle = (val) => {
    if (val === null || val === undefined) return "";
    const alpha = Math.min(0.58, 0.08 + (Math.abs(val) / scaleMax) * 0.5);
    const rgb = val >= 0 ? "47, 185, 133" : "226, 92, 103";
    return `background:rgba(${rgb},${alpha.toFixed(2)});`;
  };

  wrap.innerHTML = `
    <table class="heatmap-table">
      <thead>
        <tr>
          <th class="hm-year">Año</th>
          ${MONTH_NAMES.map((m) => `<th>${m}</th>`).join("")}
          <th class="hm-ytd">YTD</th>
        </tr>
      </thead>
      <tbody>
        ${rows
          .map(
            (r) => `
          <tr>
            <td class="hm-year">${r.year}</td>
            ${r.months
              .map((v) =>
                v === null || v === undefined
                  ? `<td class="hm-cell hm-empty">—</td>`
                  : `<td class="hm-cell" style="${cellStyle(v)}">${v >= 0 ? "+" : ""}${v.toFixed(1)}</td>`
              )
              .join("")}
            <td class="hm-cell hm-ytd" style="${cellStyle(r.ytd)}">${r.ytd >= 0 ? "+" : ""}${r.ytd.toFixed(1)}%</td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

/* ===== part_02_charts_risk_ratios.js ===== */
/* ============================================================
   Resumen chart-first: helpers y renderizadores SVG
   ============================================================ */

function histogramBins(values, binCount) {
  const vals = values.filter(isNum).map(Number);
  if (!vals.length) return { min: 0, max: 1, bins: [], maxCount: 0 };
  let min = Math.min(...vals);
  let max = Math.max(...vals);
  if (max - min < 1e-12) {
    min -= 0.5;
    max += 0.5;
  }
  const nBins = Math.max(1, binCount);
  const width = (max - min) / nBins;
  const bins = Array.from({ length: nBins }, (_, i) => ({
    lo: min + i * width,
    hi: min + (i + 1) * width,
    count: 0,
  }));
  vals.forEach((v) => {
    const idx = clamp(Math.floor((v - min) / width), 0, nBins - 1);
    bins[idx].count += 1;
  });
  return { min, max, bins, maxCount: Math.max(1, ...bins.map((b) => b.count)) };
}

function svgText(x, y, text, attrs = {}) {
  const {
    anchor = "start",
    fill = SVG.ink2,
    size = 10.5,
    weight = 400,
    cls = "",
    opacity = null,
  } = attrs;
  return `<text x="${x}" y="${y}" text-anchor="${anchor}" fill="${fill}" font-size="${size}" font-weight="${weight}"${cls ? ` class="${cls}"` : ""}${opacity !== null ? ` opacity="${opacity}"` : ""}>${escapeHtml(text)}</text>`;
}

function renderRiskChart(ctx) {
  const wrap = document.getElementById("risk-chart-wrap");
  if (!wrap) return;
  const m = ctx.metrics || {};
  const perf = m.performance || {};
  const ra = m.risk_adjusted || {};
  const risk = m.risk || {};
  const dist = m.distribution_and_trades || {};

  let rets = safeArr(ctx.returnsPct).filter(isNum).map(Number);
  if (rets.length < 5) {
    const eq = safeArr(ctx.equitySeries);
    rets = [];
    for (let i = 1; i < eq.length; i++) {
      const a = Number(eq[i - 1].equity);
      const b = Number(eq[i].equity);
      if (Number.isFinite(a) && Number.isFinite(b) && a !== 0) rets.push((b / a - 1) * 100);
    }
  }
  if (rets.length < 5) {
    wrap.innerHTML = svgEmptyChart("Sin retornos por periodo suficientes para el histograma", 560, 360);
    return;
  }

  const W = 560;
  const H = 368;
  const HX0 = 48;
  const HX1 = 326;
  const HY0 = 58;
  const HY1 = 248;
  const markers = [
    { val: isNum(risk.var_95) ? Number(risk.var_95) * 100 : null, label: "VaR 95%", raw: risk.var_95, color: SVG.fail },
    { val: isNum(risk.var_99) ? Number(risk.var_99) * 100 : null, label: "VaR 99%", raw: risk.var_99, color: "#b9414b" },
    { val: isNum(risk.cvar_95) ? Number(risk.cvar_95) * 100 : null, label: "CVaR 95%", raw: risk.cvar_95, color: SVG.warn },
    { val: isNum(risk.var_cf_95) ? Number(risk.var_cf_95) * 100 : null, label: "CF VaR 95%", raw: risk.var_cf_95, color: SVG.signal },
  ].filter((mk) => mk.val !== null && Number.isFinite(mk.val));

  let minD = Math.min(...rets);
  let maxD = Math.max(...rets);
  markers.forEach((mk) => {
    if (mk.val > maxD) maxD = mk.val;
    if (mk.val < minD) minD = mk.val;
  });
  const pad = Math.max((maxD - minD) * 0.07, 0.15);
  minD -= pad;
  maxD += pad;
  const nBins = clamp(Math.ceil(Math.sqrt(rets.length) * 1.6), 8, 18);
  const hist = histogramBins(rets, nBins);
  const xOf = (v) => HX0 + ((v - minD) / (maxD - minD)) * (HX1 - HX0);
  const yOf = (c) => HY1 - (c / hist.maxCount) * (HY1 - HY0);
  const plotW = HX1 - HX0;
  const barW = plotW / hist.bins.length;

  const xTicks = niceTicks(minD, maxD, 4).filter((t) => t >= minD && t <= maxD);
  let histSvg = "";
  [0, Math.round(hist.maxCount / 2), hist.maxCount].forEach((tick) => {
    const y = yOf(tick);
    histSvg += `<line x1="${HX0}" y1="${y.toFixed(1)}" x2="${HX1}" y2="${y.toFixed(1)}" stroke="${tick === 0 ? "rgba(255,255,255,0.14)" : SVG.soft}"${tick ? ' stroke-dasharray="2,4"' : ""}/>`;
    histSvg += svgText(HX0 - 6, y + 3.2, fmtAxisNum(tick), { anchor: "end", fill: SVG.ink3, size: 9, cls: "t-num" });
  });
  hist.bins.forEach((b, i) => {
    if (!b.count) return;
    const x = HX0 + i * barW + 0.8;
    const y = yOf(b.count);
    const h = Math.max(1.5, HY1 - y);
    const mid = (b.lo + b.hi) / 2;
    const fill = mid < 0 ? "rgba(226,92,103,0.5)" : "rgba(47,185,133,0.5)";
    histSvg += `<rect x="${x.toFixed(2)}" y="${y.toFixed(2)}" width="${Math.max(1, barW - 1.6).toFixed(2)}" height="${h.toFixed(2)}" rx="1.6" fill="${fill}"/>`;
  });
  xTicks.forEach((t) => {
    const x = xOf(t);
    histSvg += `<line x1="${x.toFixed(1)}" y1="${HY1}" x2="${x.toFixed(1)}" y2="${HY1 + 4}" stroke="rgba(255,255,255,0.16)"/>`;
    histSvg += svgText(x, HY1 + 16, `${t.toFixed(Math.abs(t) < 1 ? 1 : 0)}%`, { anchor: "middle", fill: SVG.ink3, size: 9, cls: "t-num" });
  });
  markers.forEach((mk) => {
    if (mk.val < minD || mk.val > maxD) return;
    const x = xOf(mk.val);
    histSvg += `<line x1="${x.toFixed(1)}" y1="${HY0 - 4}" x2="${x.toFixed(1)}" y2="${HY1}" stroke="${mk.color}" stroke-width="1.25" stroke-dasharray="3,3" opacity="0.92"/>`;
    histSvg += `<circle cx="${x.toFixed(1)}" cy="${HY0 - 4}" r="2.4" fill="${mk.color}"/>`;
  });
  markers.forEach((mk, i) => {
    const col = i % 2;
    const row = Math.floor(i / 2);
    const lx = HX0 + col * 142;
    const ly = 288 + row * 19;
    histSvg += `<line x1="${lx}" y1="${ly - 3}" x2="${lx + 13}" y2="${ly - 3}" stroke="${mk.color}" stroke-width="1.6" stroke-dasharray="3,2"/>`;
    histSvg += `<text x="${lx + 18}" y="${ly}" fill="${SVG.ink3}" font-size="9.5">${escapeHtml(mk.label)} <tspan class="t-num" fill="${SVG.ink2}">${escapeHtml(fmtPct(mk.raw, 2))}</tspan></text>`;
  });

  const statsLine = [
    `Vol anual ${fmtPct(risk.volatility_annual, 2)}`,
    `Downside ${fmtPct(risk.downside_deviation_annual, 2)}`,
    `Skew ${fmtNum(dist.skewness, 2)}`,
    `Ex. kurt ${fmtNum(dist.kurtosis, 2)}`,
    `Peor ${fmtPct(risk.worst_period_return, 2)}`,
  ].join("  ·  ");

  // Columna derecha: evidencia estadística
  const RX = 348;
  const RW = 204;
  let rightSvg = "";
  // PSR
  const psr = isNum(ra.psr) ? clamp(Number(ra.psr), 0, 1) : null;
  const psrCol = psr === null ? SVG.ink4 : psr >= 0.95 ? SVG.pass : psr >= 0.75 ? SVG.warn : SVG.fail;
  rightSvg += `<rect x="${RX}" y="50" width="${RW}" height="68" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
  rightSvg += svgText(RX + 10, 67, "PSR · P(Sharpe real > 0)", { fill: SVG.ink3, size: 9.2 });
  rightSvg += svgText(RX + RW - 10, 69, psr === null ? "—" : fmtPct(psr, 1), { anchor: "end", fill: psrCol, size: 16, weight: 600, cls: "t-num" });
  rightSvg += `<rect x="${RX + 10}" y="80" width="${RW - 20}" height="8" rx="4" fill="${SVG.track}"/>`;
  if (psr !== null) {
    rightSvg += `<rect x="${RX + 10}" y="80" width="${((RW - 20) * psr).toFixed(1)}" height="8" rx="4" fill="${psrCol}"/>`;
  }
  const metaX = RX + 10 + (RW - 20) * 0.95;
  rightSvg += `<line x1="${metaX.toFixed(1)}" y1="77" x2="${metaX.toFixed(1)}" y2="92" stroke="${SVG.ink1}" stroke-width="1" stroke-dasharray="2,2" opacity="0.7"/>`;
  rightSvg += svgText(RX + 10, 108, "Meta 95% · probabilidad de Sharpe positivo", { fill: SVG.ink4, size: 8.6 });

  // Track record vs MinTRL
  const actualBars = isNum(perf.bars) ? Number(perf.bars) : rets.length;
  const minTrl = isNum(ra.min_track_record_length_bars) ? Number(ra.min_track_record_length_bars) : null;
  const trScale = Math.max(actualBars, minTrl || 0, 1);
  const actualW = clamp(actualBars / trScale, 0, 1) * (RW - 20);
  rightSvg += `<rect x="${RX}" y="126" width="${RW}" height="88" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
  rightSvg += svgText(RX + 10, 142, "TRACK RECORD vs MinTRL", { fill: SVG.ink3, size: 9.2 });
  rightSvg += svgText(RX + 10, 158, "Observado", { fill: SVG.ink3, size: 8.8 });
  rightSvg += svgText(RX + RW - 10, 158, `${fmtInt(actualBars)} barras`, { anchor: "end", fill: SVG.ink2, size: 8.8, cls: "t-num" });
  rightSvg += `<rect x="${RX + 10}" y="162" width="${RW - 20}" height="7" rx="3.5" fill="${SVG.track}"/>`;
  rightSvg += `<rect x="${RX + 10}" y="162" width="${actualW.toFixed(1)}" height="7" rx="3.5" fill="${SVG.signal}"/>`;
  rightSvg += svgText(RX + 10, 184, "Mín. requerido", { fill: SVG.ink3, size: 8.8 });
  rightSvg += svgText(RX + RW - 10, 184, minTrl === null ? "no finito" : `${fmtInt(minTrl)} barras`, { anchor: "end", fill: minTrl === null ? SVG.ink4 : SVG.warn, size: 8.8, cls: "t-num" });
  rightSvg += `<rect x="${RX + 10}" y="188" width="${RW - 20}" height="7" rx="3.5" fill="${SVG.track}"/>`;
  if (minTrl !== null) {
    const minW = clamp(minTrl / trScale, 0, 1) * (RW - 20);
    rightSvg += `<rect x="${RX + 10}" y="188" width="${minW.toFixed(1)}" height="7" rx="3.5" fill="${SVG.warn}"/>`;
  }
  const trNote = minTrl === null
    ? "Sharpe observado no supera el hurdle: MinTRL infinito"
    : actualBars >= minTrl
      ? "Track record suficiente frente al mínimo exigido"
      : "Track record aún insuficiente para el Sharpe observado";
  rightSvg += svgText(RX + 10, 207, trNote, { fill: minTrl !== null && actualBars >= minTrl ? SVG.pass : SVG.ink3, size: 8.4 });

  // HAC t-stat
  const tstat = isNum(perf.hac_mean_t_stat) ? Number(perf.hac_mean_t_stat) : null;
  const tScale = Math.max(3, tstat !== null ? Math.abs(tstat) * 1.15 : 3);
  const tCx = RX + RW / 2;
  const tHalf = (RW - 24) / 2;
  const tX = (v) => tCx + clamp(v / tScale, -1, 1) * tHalf;
  const tSig = tstat !== null && Math.abs(tstat) >= 1.96;
  rightSvg += `<rect x="${RX}" y="222" width="${RW}" height="64" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
  rightSvg += svgText(RX + 10, 238, "EVIDENCIA MEDIA · HAC t-stat", { fill: SVG.ink3, size: 9.2 });
  rightSvg += svgText(RX + RW - 10, 239, tstat === null ? "—" : fmtNum(tstat, 2), { anchor: "end", fill: tstat === null ? SVG.ink4 : tSig ? SVG.pass : SVG.warn, size: 14, weight: 600, cls: "t-num" });
  rightSvg += `<rect x="${RX + 12}" y="250" width="${RW - 24}" height="6" rx="3" fill="${SVG.track}"/>`;
  [1.96, -1.96].forEach((thr) => {
    const tx = tX(thr);
    rightSvg += `<line x1="${tx.toFixed(1)}" y1="246" x2="${tx.toFixed(1)}" y2="260" stroke="${SVG.ink2}" stroke-width="1" stroke-dasharray="2,2" opacity="0.65"/>`;
  });
  rightSvg += `<line x1="${tCx}" y1="246" x2="${tCx}" y2="260" stroke="rgba(255,255,255,0.28)"/>`;
  if (tstat !== null) {
    const x0 = Math.min(tCx, tX(tstat));
    const w = Math.max(1.5, Math.abs(tX(tstat) - tCx));
    rightSvg += `<rect x="${x0.toFixed(1)}" y="250" width="${w.toFixed(1)}" height="6" rx="3" fill="${tstat >= 0 ? SVG.pass : SVG.fail}"/>`;
    rightSvg += `<circle cx="${tX(tstat).toFixed(1)}" cy="253" r="3.2" fill="${tstat >= 0 ? SVG.pass : SVG.fail}" stroke="#0b0e13" stroke-width="1.2"/>`;
  }
  const tNote = tstat === null
    ? "Sin estadístico HAC disponible"
    : `|t| ${Math.abs(tstat) >= 2.58 ? "> 2.58 (99%)" : tSig ? "> 1.96 (95%)" : "≤ 1.96 (no significativo)"} · lags ${isNum(perf.hac_mean_maxlags) ? fmtNum(perf.hac_mean_maxlags, 0) : "—"}`;
  rightSvg += svgText(RX + 10, 276, tNote, { fill: SVG.ink3, size: 8.4 });

  // CAGR recortado
  rightSvg += `<rect x="${RX}" y="294" width="${RW}" height="62" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
  rightSvg += svgText(RX + 10, 309, "CAGR ROBUSTO · RECORTE DE COLAS", { fill: SVG.ink3, size: 9.2 });
  const cagrRows = [
    ["CAGR", perf.cagr, SVG.signal],
    ["Sin mejor", perf.cagr_trimmed_top1, SVG.warn],
    ["Sin peor", perf.cagr_trimmed_bottom1, SVG.pass],
  ];
  const cagrVals = cagrRows.map((r) => r[1]).filter(isNum).map(Number);
  const cMax = Math.max(0.01, ...cagrVals.map((v) => Math.abs(v)));
  cagrRows.forEach(([label, val, color], i) => {
    const y = 322 + i * 12;
    rightSvg += svgText(RX + 10, y, label, { fill: SVG.ink3, size: 8.6 });
    rightSvg += `<rect x="${RX + 62}" y="${y - 6}" width="88" height="5.5" rx="2.75" fill="${SVG.track}"/>`;
    if (isNum(val)) {
      const w = clamp(Math.abs(Number(val)) / cMax, 0, 1) * 88;
      rightSvg += `<rect x="${RX + 62}" y="${y - 6}" width="${Math.max(1.5, w).toFixed(1)}" height="5.5" rx="2.75" fill="${Number(val) >= 0 ? color : SVG.fail}"/>`;
    }
    rightSvg += svgText(RX + RW - 10, y, fmtPct(val, 2), { anchor: "end", fill: isNum(val) ? (Number(val) >= 0 ? SVG.ink1 : SVG.fail) : SVG.ink4, size: 9, cls: "t-num" });
  });

  wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Distribución de retornos, VaR, PSR y evidencia estadística">
    ${svgText(8, 17, "Retornos por periodo (%) · frecuencia y colas", { fill: SVG.ink2, size: 10.5, weight: 500 })}
    ${svgText(8, 33, statsLine, { fill: SVG.ink3, size: 9 })}
    ${histSvg}
    ${rightSvg}
  </svg>`;
}

function renderRatiosChart(ctx) {
  const wrap = document.getElementById("ratios-chart-wrap");
  if (!wrap) return;
  const m = ctx.metrics || {};
  const ra = m.risk_adjusted || {};
  const dist = m.distribution_and_trades || {};
  const rows = [
    { label: "Sharpe Ratio", v: ra.sharpe, ci: [ra.sharpe_ci_95_low, ra.sharpe_ci_95_high] },
    { label: "Sortino Ratio", v: ra.sortino, ci: [ra.sortino_ci_95_low, ra.sortino_ci_95_high] },
    { label: "Calmar Ratio", v: ra.calmar },
    { label: "Omega Ratio", v: ra.omega },
    { label: "Martin (UPI)", v: ra.martin_ratio },
    { label: "Sterling Ratio", v: ra.sterling_ratio },
    { label: "Recovery Factor", v: ra.recovery_factor },
    { label: "Gain / Pain", v: dist.gain_to_pain_ratio },
    { label: "Tail Ratio", v: dist.tail_ratio },
    { label: "SQN", v: dist.sqn },
  ];
  const hasAny = rows.some((r) => isNum(r.v));
  if (!hasAny) {
    wrap.innerHTML = svgEmptyChart("Sin ratios ajustados por riesgo disponibles", 560, 360);
    return;
  }
  const extras = [];
  rows.forEach((r) => {
    if (isNum(r.v)) extras.push(Number(r.v));
    if (r.ci) r.ci.forEach((c) => { if (isNum(c)) extras.push(Number(c)); });
  });
  let lo = Math.min(0, ...extras);
  let hi = Math.max(0, ...extras);
  const span0 = Math.max(hi - lo, 1e-6);
  lo -= span0 * 0.07;
  hi += span0 * 0.07;
  const W = 560;
  const PAD_L = 112;
  const PAD_R = 78;
  const TOP = 46;
  const ROW_H = 34;
  const H = TOP + rows.length * ROW_H + 30;
  const X0 = PAD_L;
  const X1 = W - PAD_R;
  const xOf = (v) => X0 + ((v - lo) / (hi - lo)) * (X1 - X0);
  const xZero = xOf(0);
  const ticks = niceTicks(lo, hi, 4).filter((t) => t >= lo && t <= hi);

  let body = "";
  ticks.forEach((t) => {
    const x = xOf(t);
    body += `<line x1="${x.toFixed(1)}" y1="${TOP - 8}" x2="${x.toFixed(1)}" y2="${H - 22}" stroke="${SVG.soft}"/>`;
    body += svgText(x, H - 9, fmtNum(t, Math.abs(t) < 10 ? 1 : 0), { anchor: "middle", fill: SVG.ink3, size: 8.8, cls: "t-num" });
  });
  body += `<line x1="${xZero.toFixed(1)}" y1="${TOP - 12}" x2="${xZero.toFixed(1)}" y2="${H - 20}" stroke="rgba(255,255,255,0.24)" stroke-width="1"/>`;

  rows.forEach((r, i) => {
    const y = TOP + i * ROW_H + 8;
    const val = isNum(r.v) ? Number(r.v) : null;
    const col = val === null ? SVG.ink4 : val > 0 ? SVG.pass : val < 0 ? SVG.fail : SVG.ink2;
    body += svgText(8, y + 2, r.label, { fill: val === null ? SVG.ink4 : SVG.ink2, size: 10.8 });
    if (r.ci && (isNum(r.ci[0]) || isNum(r.ci[1]))) {
      const ciTxt = `IC95% [${fmtNum(r.ci[0], 2)}, ${fmtNum(r.ci[1], 2)}]`;
      body += svgText(8, y + 14, ciTxt, { fill: SVG.ink4, size: 8.2, cls: "t-num" });
    }
    body += `<line x1="${X0}" y1="${y}" x2="${X1}" y2="${y}" stroke="${SVG.track}" stroke-width="3" stroke-linecap="round"/>`;
    if (val !== null) {
      const xv = xOf(val);
      body += `<line x1="${xZero.toFixed(1)}" y1="${y}" x2="${xv.toFixed(1)}" y2="${y}" stroke="${col}" stroke-width="2.2" opacity="0.55"/>`;
      if (r.ci && isNum(r.ci[0]) && isNum(r.ci[1])) {
        const a = clamp(xOf(Number(r.ci[0])), X0, X1);
        const b = clamp(xOf(Number(r.ci[1])), X0, X1);
        body += `<line x1="${a.toFixed(1)}" y1="${y}" x2="${b.toFixed(1)}" y2="${y}" stroke="${SVG.ink2}" stroke-width="1.2" opacity="0.85"/>`;
        body += `<line x1="${a.toFixed(1)}" y1="${y - 4}" x2="${a.toFixed(1)}" y2="${y + 4}" stroke="${SVG.ink2}" stroke-width="1.2"/>`;
        body += `<line x1="${b.toFixed(1)}" y1="${y - 4}" x2="${b.toFixed(1)}" y2="${y + 4}" stroke="${SVG.ink2}" stroke-width="1.2"/>`;
      }
      body += `<circle cx="${xv.toFixed(1)}" cy="${y}" r="4.6" fill="${col}" stroke="#0b0e13" stroke-width="1.5"/>`;
    }
    body += svgText(W - 8, y + 4, val === null ? "—" : fmtNum(val, 2), { anchor: "end", fill: val === null ? SVG.ink4 : SVG.ink1, size: 11.5, weight: 600, cls: "t-num" });
  });

  wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Ratios ajustados por riesgo con intervalos de confianza">
    ${svgText(8, 17, "Lollipop de ratios · línea 0 = neutro · bigotes = IC 95% bootstrap", { fill: SVG.ink2, size: 10.5, weight: 500 })}
    ${svgText(8, 31, "Verde > 0 · rojo < 0 · escala común entre métricas anualizadas", { fill: SVG.ink4, size: 8.8 })}
    ${body}
  </svg>`;
}

/* ===== part_03_chart_benchmark.js ===== */
function fmtPvalue(v) {
  if (!isNum(v)) return "—";
  const n = Number(v);
  return n < 0.001 ? "<0.001" : n.toFixed(3);
}

function renderBenchmarkChart(ctx) {
  const wrap = document.getElementById("benchmark-chart-wrap");
  if (!wrap) return;
  const m = ctx.metrics || {};
  const bm = m.benchmark || {};
  const perf = m.performance || {};
  const risk = m.risk || {};
  const ra = m.risk_adjusted || {};
  const costs = m.costs_and_structure || {};
  if (!Object.keys(bm).length) {
    wrap.innerHTML = svgEmptyChart("Sin benchmark asociado a este experimento", 1040, 320, "Ejecuta con un benchmark válido para ver α/β, captura y costes.");
    return;
  }

  const W = 1040;
  const H = 360;
  const AX0 = 10;
  const AX1 = 436;
  const BX0 = 446;
  const BX1 = 716;
  const CX0 = 726;
  const CX1 = 1036;
  let out = "";

  /* ---------- Panel A: dispersión + regresión ---------- */
  let pts = safeArr(ctx.benchmarkPoints)
    .filter((p) => isNum(p.s) && isNum(p.b))
    .map((p) => ({ s: Number(p.s), b: Number(p.b) }));
  if (pts.length < 3) {
    const eq = safeArr(ctx.equitySeries);
    pts = [];
    for (let i = 1; i < eq.length; i++) {
      const prevS = Number(eq[i - 1].equity);
      const curS = Number(eq[i].equity);
      const prevB = Number(eq[i - 1].benchmark_equity);
      const curB = Number(eq[i].benchmark_equity);
      if ([prevS, curS, prevB, curB].every(Number.isFinite) && prevS !== 0 && prevB !== 0) {
        pts.push({ s: (curS / prevS - 1) * 100, b: (curB / prevB - 1) * 100 });
      }
    }
  }
  out += svgText(AX0, 17, "Dispersión vs benchmark · α/β OLS + HAC", { fill: SVG.ink2, size: 10.5, weight: 500 });

  const PX0 = 50;
  const PX1 = 424;
  const PY0 = 50;
  const PY1 = 236;
  if (pts.length >= 3) {
    if (pts.length > 700) {
      const step = Math.ceil(pts.length / 700);
      pts = pts.filter((_, i) => i % step === 0);
    }
    const allVals = [];
    pts.forEach((p) => { allVals.push(p.s, p.b); });
    let lo = Math.min(...allVals);
    let hi = Math.max(...allVals);
    const span0 = Math.max(hi - lo, 1e-6);
    lo -= span0 * 0.07;
    hi += span0 * 0.07;
    const sx = (v) => PX0 + ((v - lo) / (hi - lo)) * (PX1 - PX0);
    const sy = (v) => PY1 - ((v - lo) / (hi - lo)) * (PY1 - PY0);
    const clipId = `bm-scatter-clip-${++_svgUid}`;
    out += `<clipPath id="${clipId}"><rect x="${PX0}" y="${PY0}" width="${PX1 - PX0}" height="${PY1 - PY0}"/></clipPath>`;
    const ticks = niceTicks(lo, hi, 4).filter((t) => t >= lo && t <= hi);
    ticks.forEach((t) => {
      const gx = sx(t);
      const gy = sy(t);
      out += `<line x1="${gx.toFixed(1)}" y1="${PY0}" x2="${gx.toFixed(1)}" y2="${PY1}" stroke="${Math.abs(t) < 1e-9 ? "rgba(255,255,255,0.2)" : SVG.soft}"/>`;
      out += `<line x1="${PX0}" y1="${gy.toFixed(1)}" x2="${PX1}" y2="${gy.toFixed(1)}" stroke="${Math.abs(t) < 1e-9 ? "rgba(255,255,255,0.2)" : SVG.soft}"/>`;
      out += svgText(gx, PY1 + 14, fmtNum(t, Math.abs(t) < 10 ? 1 : 0), { anchor: "middle", fill: SVG.ink3, size: 8.6, cls: "t-num" });
      out += svgText(PX0 - 6, gy + 3, fmtNum(t, Math.abs(t) < 10 ? 1 : 0), { anchor: "end", fill: SVG.ink3, size: 8.6, cls: "t-num" });
    });
    out += `<rect x="${PX0}" y="${PY0}" width="${PX1 - PX0}" height="${PY1 - PY0}" fill="none" stroke="rgba(255,255,255,0.08)"/>`;
    out += svgText((PX0 + PX1) / 2, PY1 + 28, "Retorno del benchmark por periodo (%)", { anchor: "middle", fill: SVG.ink4, size: 8.6 });
    out += `<g clip-path="url(#${clipId})">`;
    out += `<line x1="${sx(lo).toFixed(1)}" y1="${sy(lo).toFixed(1)}" x2="${sx(hi).toFixed(1)}" y2="${sy(hi).toFixed(1)}" stroke="${SVG.bm}" stroke-width="1.2" stroke-dasharray="5,4" opacity="0.7"/>`;
    pts.forEach((p) => {
      out += `<circle cx="${sx(p.b).toFixed(2)}" cy="${sy(p.s).toFixed(2)}" r="1.75" fill="${SVG.signal}" opacity="0.55"/>`;
    });
    if (isNum(bm.beta)) {
      const ppy = isNum(perf.periods_per_year) && Number(perf.periods_per_year) > 0 ? Number(perf.periods_per_year) : 252;
      const alphaPct = isNum(bm.alpha_annual) ? (Number(bm.alpha_annual) * 100) / ppy : 0;
      const beta = Number(bm.beta);
      out += `<line x1="${sx(lo).toFixed(1)}" y1="${sy(beta * lo + alphaPct).toFixed(1)}" x2="${sx(hi).toFixed(1)}" y2="${sy(beta * hi + alphaPct).toFixed(1)}" stroke="${SVG.warn}" stroke-width="1.6"/>`;
    }
    out += `</g>`;
    out += svgText(PX0, PY0 - 5, "Estrategia (%)", { fill: SVG.ink4, size: 8.3 });
  } else {
    out += `<rect x="${PX0}" y="${PY0}" width="${PX1 - PX0}" height="${PY1 - PY0}" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
    out += svgText((PX0 + PX1) / 2, (PY0 + PY1) / 2, "Sin pares de retorno alineados suficientes", { anchor: "middle", fill: SVG.ink3, size: 10.5 });
  }

  const alphaLine = `α anual ${fmtPct(bm.alpha_annual, 2)} · p OLS ${fmtPvalue(bm.alpha_pvalue)} · p HAC ${fmtPvalue(bm.alpha_hac_pvalue)}`;
  const betaLine = `β ${fmtNum(bm.beta, 2)} · p HAC β ${fmtPvalue(bm.beta_hac_pvalue)} · R² ${fmtNum(bm.r_squared, 3)} · Corr ${fmtNum(bm.correlation, 2)} · IR ${fmtNum(bm.information_ratio, 2)}`;
  const activeLine = `TE ${fmtPct(bm.tracking_error_annual, 2)} · Activo anual ${fmtPct(bm.active_return_annual, 2)} · Batting ${fmtNum(bm.batting_average_pct, 1)}% · Beat 12m ${isNum(bm.beat_rate_12m_pct) ? `${fmtNum(bm.beat_rate_12m_pct, 1)}%` : "—"}`;
  const modelLine = `Treynor ${fmtNum(bm.treynor_ratio, 2)} · Barras ${fmtNum(bm.aligned_bars, 0)} · Lags HAC ${fmtNum(bm.hac_maxlags, 0)} · Vol BM ${fmtPct(bm.benchmark_volatility_annual, 2)}`;
  out += svgText(AX0, 292, alphaLine, { fill: SVG.ink2, size: 8.8, cls: "t-num" });
  out += svgText(AX0, 306, betaLine, { fill: SVG.ink2, size: 8.8, cls: "t-num" });
  out += svgText(AX0, 320, activeLine, { fill: SVG.ink2, size: 8.8, cls: "t-num" });
  out += svgText(AX0, 334, modelLine, { fill: SVG.ink3, size: 8.8, cls: "t-num" });
  if (pts.length >= 3) {
    out += `<circle cx="${PX0 + 4}" cy="345" r="2.2" fill="${SVG.signal}"/>`;
    out += svgText(PX0 + 11, 348, "Pares de retorno", { fill: SVG.ink4, size: 8.4 });
    out += `<line x1="${PX0 + 104}" y1="345" x2="${PX0 + 116}" y2="345" stroke="${SVG.warn}" stroke-width="1.6"/>`;
    out += svgText(PX0 + 120, 348, "Regresión OLS", { fill: SVG.ink4, size: 8.4 });
    out += `<line x1="${PX0 + 208}" y1="345" x2="${PX0 + 222}" y2="345" stroke="${SVG.bm}" stroke-width="1.2" stroke-dasharray="4,3"/>`;
    out += svgText(PX0 + 226, 348, "y = x", { fill: SVG.ink4, size: 8.4 });
  }

  // separadores
  out += `<line x1="${AX1 + 5}" y1="8" x2="${AX1 + 5}" y2="${H - 12}" stroke="${SVG.grid}"/>`;
  out += `<line x1="${BX1 + 5}" y1="8" x2="${BX1 + 5}" y2="${H - 12}" stroke="${SVG.grid}"/>`;

  /* ---------- Panel B: captura y comparativa de riesgo ---------- */
  out += svgText(BX0, 17, "Captura alcista / bajista", { fill: SVG.ink2, size: 10.5, weight: 500 });
  out += svgText(BX0, 32, "100% = movimiento del benchmark", { fill: SVG.ink4, size: 8.5 });
  const capX0 = BX0 + 16;
  const capX1 = BX1 - 8;
  const capW = capX1 - capX0;
  const upCap = isNum(bm.upside_capture_pct) ? Number(bm.upside_capture_pct) : null;
  const downCap = isNum(bm.downside_capture_pct) ? Number(bm.downside_capture_pct) : null;
  const capMax = Math.max(120, (upCap || 0) * 1.08, (downCap || 0) * 1.08);
  const capPos = (v) => capX0 + clamp(v / capMax, 0, 1) * capW;
  const capRows = [
    { label: "Alcista", v: upCap, y: 54, col: SVG.pass },
    { label: "Bajista", v: downCap, y: 84, col: downCap !== null && downCap > 100 ? SVG.fail : SVG.signal },
  ];
  capRows.forEach((row) => {
    out += svgText(BX0, row.y, row.label, { fill: SVG.ink3, size: 9.2 });
    out += svgText(BX1, row.y, row.v === null ? "—" : `${fmtNum(row.v, 1)}%`, { anchor: "end", fill: row.v === null ? SVG.ink4 : SVG.ink1, size: 10.2, weight: 600, cls: "t-num" });
    out += `<rect x="${capX0}" y="${row.y + 5}" width="${capW}" height="12" rx="4" fill="${SVG.track}"/>`;
    if (row.v !== null) {
      out += `<rect x="${capX0}" y="${row.y + 5}" width="${Math.max(1.5, capPos(row.v) - capX0).toFixed(1)}" height="12" rx="4" fill="${row.col}"/>`;
    }
  });
  const x100 = capPos(100);
  out += `<line x1="${x100.toFixed(1)}" y1="50" x2="${x100.toFixed(1)}" y2="104" stroke="${SVG.ink1}" stroke-width="1" stroke-dasharray="2,2" opacity="0.55"/>`;
  out += svgText(x100, 113, "100%", { anchor: "middle", fill: SVG.ink3, size: 8.2, cls: "t-num" });

  const capRatio = isNum(bm.capture_ratio) ? Number(bm.capture_ratio) : null;
  const crGood = capRatio !== null && capRatio >= 1;
  out += `<rect x="${BX0}" y="124" width="${BX1 - BX0}" height="48" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
  out += svgText(BX0 + 10, 141, "Capture ratio (alcista / bajista)", { fill: SVG.ink3, size: 9 });
  out += svgText(BX1 - 8, 143, capRatio === null ? "—" : `${fmtNum(capRatio, 2)}x`, { anchor: "end", fill: capRatio === null ? SVG.ink4 : crGood ? SVG.pass : SVG.warn, size: 14, weight: 600, cls: "t-num" });
  out += svgText(BX0 + 10, 160, capRatio === null ? "Sin datos suficientes" : crGood ? "Captura más subida que bajada" : "Captura desfavorable de la bajada", { fill: crGood ? SVG.pass : SVG.ink3, size: 8.6 });

  const volStrat = isNum(risk.volatility_annual) ? Number(risk.volatility_annual) * 100 : null;
  const volBm = isNum(bm.benchmark_volatility_annual) ? Number(bm.benchmark_volatility_annual) * 100 : null;
  out += svgText(BX0, 192, "Volatilidad anual (%)", { fill: SVG.ink3, size: 9.2 });
  const volMax = Math.max(1, (volStrat || 0) * 1.12, (volBm || 0) * 1.12);
  [
    { label: "Estrategia", v: volStrat, y: 206, col: SVG.signal },
    { label: "Benchmark", v: volBm, y: 230, col: SVG.bm },
  ].forEach((row) => {
    out += svgText(BX0, row.y, row.label, { fill: SVG.ink3, size: 8.8 });
    out += svgText(BX1, row.y, row.v === null ? "—" : `${fmtNum(row.v, 2)}%`, { anchor: "end", fill: row.v === null ? SVG.ink4 : SVG.ink2, size: 9.2, cls: "t-num" });
    out += `<rect x="${capX0}" y="${row.y + 4}" width="${capW}" height="7" rx="3.5" fill="${SVG.track}"/>`;
    if (row.v !== null) {
      const w = clamp(row.v / volMax, 0, 1) * capW;
      out += `<rect x="${capX0}" y="${row.y + 4}" width="${Math.max(1.5, w).toFixed(1)}" height="7" rx="3.5" fill="${row.col}"/>`;
    }
  });

  const sharpeS = isNum(ra.sharpe) ? Number(ra.sharpe) : null;
  const sharpeB = isNum(bm.benchmark_sharpe) ? Number(bm.benchmark_sharpe) : null;
  out += svgText(BX0, 262, "Sharpe anual (línea 0 central)", { fill: SVG.ink3, size: 9.2 });
  const shMax = Math.max(0.5, (sharpeS !== null ? Math.abs(sharpeS) : 0) * 1.15, (sharpeB !== null ? Math.abs(sharpeB) : 0) * 1.15);
  const shMid = capX0 + capW / 2;
  const shX = (v) => shMid + clamp(v / shMax, -1, 1) * (capW / 2);
  out += `<line x1="${shMid.toFixed(1)}" y1="278" x2="${shMid.toFixed(1)}" y2="316" stroke="rgba(255,255,255,0.22)"/>`;
  [
    { label: "Estrategia", v: sharpeS, y: 286, col: SVG.pass },
    { label: "Benchmark", v: sharpeB, y: 310, col: SVG.bm },
  ].forEach((row) => {
    out += svgText(BX0, row.y + 1, row.label, { fill: SVG.ink3, size: 8.8 });
    out += svgText(BX1, row.y + 1, row.v === null ? "—" : fmtNum(row.v, 2), { anchor: "end", fill: row.v === null ? SVG.ink4 : SVG.ink2, size: 9.2, cls: "t-num" });
    out += `<rect x="${capX0}" y="${row.y + 4}" width="${capW}" height="6" rx="3" fill="${SVG.track}"/>`;
    if (row.v !== null) {
      const xv = shX(row.v);
      const x = Math.min(shMid, xv);
      const w = Math.max(1.5, Math.abs(xv - shMid));
      out += `<rect x="${x.toFixed(1)}" y="${row.y + 4}" width="${w.toFixed(1)}" height="6" rx="3" fill="${row.v >= 0 ? row.col : SVG.fail}"/>`;
    }
  });

  /* ---------- Panel C: retorno vs BM, costes y estructura ---------- */
  out += svgText(CX0, 17, "Retorno vs benchmark · costes y estructura", { fill: SVG.ink2, size: 10.5, weight: 500 });
  const retS = isNum(perf.total_return) ? Number(perf.total_return) * 100 : null;
  const retB = isNum(bm.benchmark_total_return) ? Number(bm.benchmark_total_return) * 100 : null;
  const retVals = [retS, retB].filter(isNum);
  let rLo = Math.min(0, ...retVals);
  let rHi = Math.max(0, ...retVals);
  if (Math.abs(rHi - rLo) < 1e-6) { rLo = -1; rHi = 1; }
  const retPad = (rHi - rLo) * 0.04;
  rLo -= retPad;
  rHi += retPad;
  const rX = (v) => CX0 + ((v - rLo) / (rHi - rLo)) * (CX1 - CX0);
  const rZero = rX(0);
  out += `<line x1="${rZero.toFixed(1)}" y1="38" x2="${rZero.toFixed(1)}" y2="88" stroke="rgba(255,255,255,0.22)"/>`;
  [
    { label: "Estrategia", v: retS, col: SVG.signal, ly: 43, by: 47 },
    { label: "Benchmark B&H", v: retB, col: SVG.bm, ly: 66, by: 70 },
  ].forEach((row) => {
    out += svgText(CX0, row.ly, row.label, { fill: SVG.ink3, size: 8.8 });
    out += svgText(CX1, row.ly, row.v === null ? "—" : fmtSignedPctPoint(row.v, 2), { anchor: "end", fill: row.v === null ? SVG.ink4 : row.v >= 0 ? SVG.pass : SVG.fail, size: 9.4, weight: 600, cls: "t-num" });
    out += `<rect x="${CX0}" y="${row.by}" width="${CX1 - CX0}" height="8" rx="4" fill="${SVG.track}"/>`;
    if (row.v !== null) {
      const xv = rX(row.v);
      const x = Math.min(rZero, xv);
      const w = Math.max(1.5, Math.abs(xv - rZero));
      out += `<rect x="${x.toFixed(1)}" y="${row.by}" width="${w.toFixed(1)}" height="8" rx="4" fill="${row.v >= 0 ? row.col : SVG.fail}"/>`;
    }
  });

  out += `<line x1="${CX0}" y1="96" x2="${CX1}" y2="96" stroke="${SVG.soft}"/>`;
  out += svgText(CX0, 111, "Composición de la fricción", { fill: SVG.ink3, size: 9.2 });
  const costParts = [
    { key: "Comisión", v: costs.total_commission, col: SVG.signal },
    { key: "Slippage", v: costs.total_slippage, col: SVG.warn },
    { key: "Spread", v: costs.total_spread, col: SVG.synth },
    { key: "Financiación", v: costs.total_financing, col: SVG.fail },
  ];
  const totalCosts = isNum(costs.total_costs) ? Number(costs.total_costs) : sum(costParts.map((p) => (isNum(p.v) ? Math.abs(Number(p.v)) : 0)));
  const barW = CX1 - CX0;
  const stackY = 117;
  const stackH = 12;
  const clipStack = `cost-clip-${++_svgUid}`;
  out += `<clipPath id="${clipStack}"><rect x="${CX0}" y="${stackY}" width="${barW}" height="${stackH}" rx="4"/></clipPath>`;
  out += `<rect x="${CX0}" y="${stackY}" width="${barW}" height="${stackH}" rx="4" fill="${SVG.track}"/>`;
  if (totalCosts > 1e-12) {
    let acc = 0;
    out += `<g clip-path="url(#${clipStack})">`;
    costParts.forEach((p) => {
      const val = isNum(p.v) ? Math.max(0, Number(p.v)) : 0;
      const w = (val / totalCosts) * barW;
      if (w > 0.1) {
        out += `<rect x="${(CX0 + acc).toFixed(2)}" y="${stackY}" width="${Math.max(0.5, w).toFixed(2)}" height="${stackH}" fill="${p.col}"/>`;
      }
      acc += w;
    });
    out += `</g>`;
  }
  costParts.forEach((p, i) => {
    const col = i % 2;
    const row = Math.floor(i / 2);
    const lx = CX0 + col * 156;
    const ly = 147 + row * 15;
    out += `<circle cx="${lx + 3}" cy="${ly - 3}" r="3" fill="${p.col}"/>`;
    out += `<text x="${lx + 10}" y="${ly}" fill="${SVG.ink3}" font-size="8.6">${escapeHtml(p.key)} <tspan dx="3" class="t-num" fill="${SVG.ink2}">$${escapeHtml(fmtMoney(p.v))}</tspan></text>`;
  });

  const costRatio = isNum(costs.costs_pct_of_abs_gross) ? Number(costs.costs_pct_of_abs_gross) : null;
  const crCol = costRatio === null ? SVG.ink4 : costRatio < 0.2 ? SVG.pass : costRatio < 0.5 ? SVG.warn : SVG.fail;
  out += svgText(CX0, 180, "Costes sobre PnL bruto", { fill: SVG.ink3, size: 9.2 });
  out += svgText(CX1, 180, costRatio === null ? "—" : fmtPct(costRatio, 1), { anchor: "end", fill: crCol, size: 10, weight: 600, cls: "t-num" });
  out += `<rect x="${CX0}" y="186" width="${barW}" height="6" rx="3" fill="${SVG.track}"/>`;
  if (costRatio !== null) {
    const w = clamp(costRatio, 0, 1) * barW;
    out += `<rect x="${CX0}" y="186" width="${Math.max(1.5, w).toFixed(1)}" height="6" rx="3" fill="${crCol}"/>`;
  }
  const markX = CX0 + barW * 0.25;
  out += `<line x1="${markX.toFixed(1)}" y1="183" x2="${markX.toFixed(1)}" y2="195" stroke="${SVG.ink2}" stroke-width="1" stroke-dasharray="2,2" opacity="0.6"/>`;
  out += svgText(CX0, 210, "Amarillo si >20% · rojo si >50% del bruto", { fill: SVG.ink4, size: 8.2 });

  out += svgText(CX0, 230, `Turnover ${fmtNum(costs.turnover, 2)}x · Exposición media ${fmtPct(costs.avg_exposure_pct, 1)} · Capadas ${fmtNum(costs.liquidity_capped_orders, 0)}`, { fill: SVG.ink2, size: 8.7, cls: "t-num" });
  out += svgText(CX0, 246, `Costes totales $${fmtMoney(totalCosts)}`, { fill: SVG.ink3, size: 8.7, cls: "t-num" });
  out += svgText(CX0, 262, `Benchmark B&H · ret ${fmtPct(bm.benchmark_total_return, 2)} · Sharpe ${fmtNum(bm.benchmark_sharpe, 2)}`, { fill: SVG.ink3, size: 8.5, cls: "t-num" });
  out += svgText(CX0, 278, `Vol BM ${fmtPct(bm.benchmark_volatility_annual, 2)} · TE ${fmtPct(bm.tracking_error_annual, 2)} · IR ${fmtNum(bm.information_ratio, 2)}`, { fill: SVG.ink3, size: 8.5, cls: "t-num" });

  wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Benchmark, captura y costes">
    ${out}
  </svg>`;
}

/* ===== part_04_charts_dd_trades_side.js ===== */
function renderDrawdownYearChart(ctx) {
  const wrap = document.getElementById("drawdown-chart-wrap");
  if (!wrap) return;
  const m = ctx.metrics || {};
  const risk = m.risk || {};
  const episodes = safeArr(risk.top_drawdowns).slice(0, 5);
  let yearly = safeArr(m.calendar?.yearly)
    .filter((r) => isNum(r.year) && isNum(r.return_pct))
    .map((r) => ({ year: Number(r.year), value: Number(r.return_pct) }));
  if (!yearly.length) {
    const byYear = new Map();
    safeArr(ctx.monthlyReturns).forEach((row) => {
      const y = Number(row.year);
      const months = safeArr(row.months).filter(isNum).map((v) => Number(v) / 100);
      if (Number.isFinite(y) && months.length) {
        const comp = (months.reduce((acc, r) => acc * (1 + r), 1) - 1) * 100;
        byYear.set(y, comp);
      }
    });
    yearly = Array.from(byYear.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([year, value]) => ({ year, value }));
  }
  if (!episodes.length && !yearly.length) {
    wrap.innerHTML = svgEmptyChart("Sin episodios de drawdown ni retorno anual disponibles", 560, 330);
    return;
  }

  const W = 560;
  const H = 354;
  let out = "";
  out += svgText(8, 17, "Episodios de drawdown · peores caídas pico → valle", { fill: SVG.ink2, size: 10.5, weight: 500 });
  out += svgText(
    8,
    32,
    `DD máx ${fmtPct(risk.max_drawdown_pct, 2)} · Dur. máx ${fmtNum(risk.max_drawdown_duration_bars, 0)} barras · Ulcer ${fmtNum(risk.ulcer_index_pct, 2)} · Pain ${fmtNum(risk.pain_index_pct, 2)}`,
    { fill: SVG.ink3, size: 9, cls: "t-num" }
  );
  out += svgText(8, 52, "Top drawdowns (profundidad, duración y recuperación)", { fill: SVG.ink3, size: 9.2 });

  if (episodes.length) {
    const maxDepth = Math.max(...episodes.map((e) => Math.abs(Number(e.depth_pct) || 0)), 1e-9);
    const BX0 = 196;
    const BX1 = 476;
    const BW = BX1 - BX0;
    episodes.forEach((e, i) => {
      const y = 68 + i * 33;
      const depth = Math.abs(Number(e.depth_pct) || 0);
      const w = clamp(depth / maxDepth, 0, 1) * BW;
      out += svgText(8, y + 3, `#${i + 1} ${fmtShortDate(e.start)} → ${fmtShortDate(e.trough)}`, { fill: SVG.ink2, size: 9, cls: "t-num" });
      const sub = e.ongoing
        ? `${fmtNum(e.length_bars, 0)} barras · EN CURSO`
        : `${fmtNum(e.length_bars, 0)} barras · rec. ${fmtNum(e.recovery_bars, 0)}b`;
      out += svgText(8, y + 15, sub, { fill: e.ongoing ? SVG.fail : SVG.ink4, size: 8.2, cls: "t-num" });
      out += `<rect x="${BX0}" y="${y - 1}" width="${BW}" height="10" rx="4" fill="${SVG.track}"/>`;
      if (depth > 0) {
        out += `<rect x="${BX0}" y="${y - 1}" width="${Math.max(1.5, w).toFixed(1)}" height="10" rx="4" fill="${e.ongoing ? "#b9414b" : SVG.fail}" opacity="0.9"/>`;
      }
      out += svgText(552, y + 7, fmtPct(e.depth_pct, 2), { anchor: "end", fill: SVG.fail, size: 9.8, weight: 600, cls: "t-num" });
    });
  } else {
    out += `<rect x="8" y="62" width="544" height="44" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
    out += svgText(280, 88, "Sin episodios de drawdown registrados", { anchor: "middle", fill: SVG.ink3, size: 10 });
  }

  out += `<line x1="8" y1="232" x2="552" y2="232" stroke="${SVG.soft}"/>`;
  out += svgText(8, 250, "Retorno anual compuesto (%)", { fill: SVG.ink3, size: 9.4, weight: 500 });
  if (yearly.length) {
    const PX0 = 42;
    const PX1 = 548;
    const PY0 = 262;
    const PY1 = 318;
    const vals = yearly.map((r) => r.value);
    const posMax = Math.max(0, ...vals);
    const negMin = Math.min(0, ...vals);
    const span = Math.max(posMax - negMin, 1e-6);
    const yOf = (v) => PY1 - ((v - negMin) / span) * (PY1 - PY0);
    const zeroY = yOf(0);
    out += `<line x1="${PX0}" y1="${zeroY.toFixed(1)}" x2="${PX1}" y2="${zeroY.toFixed(1)}" stroke="rgba(255,255,255,0.2)"/>`;
    out += `<line x1="${PX0}" y1="${yOf(posMax).toFixed(1)}" x2="${PX1}" y2="${yOf(posMax).toFixed(1)}" stroke="${SVG.soft}" stroke-dasharray="2,4"/>`;
    out += `<line x1="${PX0}" y1="${yOf(negMin).toFixed(1)}" x2="${PX1}" y2="${yOf(negMin).toFixed(1)}" stroke="${SVG.soft}" stroke-dasharray="2,4"/>`;
    out += svgText(PX0 - 6, yOf(posMax) + 3, fmtAxisNum(posMax), { anchor: "end", fill: SVG.ink4, size: 8.2, cls: "t-num" });
    out += svgText(PX0 - 6, yOf(negMin) + 3, fmtAxisNum(negMin), { anchor: "end", fill: SVG.ink4, size: 8.2, cls: "t-num" });
    const slot = (PX1 - PX0) / yearly.length;
    const barW = clamp(slot * 0.56, 4, 30);
    const labelEvery = yearly.length > 16 ? Math.ceil(yearly.length / 12) : 1;
    yearly.forEach((r, i) => {
      const cx = PX0 + slot * (i + 0.5);
      const x = cx - barW / 2;
      const yv = yOf(r.value);
      const top = Math.min(zeroY, yv);
      const h = Math.max(1.2, Math.abs(yv - zeroY));
      const col = r.value >= 0 ? SVG.pass : SVG.fail;
      out += `<rect x="${x.toFixed(1)}" y="${top.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="${col}" opacity="0.88"/>`;
      const valY = r.value >= 0 ? Math.max(PY0 + 8, yv - 4) : Math.min(PY1 + 10, yv + 10);
      out += svgText(cx, valY, `${r.value >= 0 ? "+" : ""}${fmtNum(r.value, 1)}`, { anchor: "middle", fill: r.value >= 0 ? SVG.pass : SVG.fail, size: 8.4, cls: "t-num" });
      if (i % labelEvery === 0 || i === yearly.length - 1) {
        out += svgText(cx, 337, String(r.year), { anchor: "middle", fill: SVG.ink3, size: 8.4, cls: "t-num" });
      }
    });
  } else {
    out += `<rect x="8" y="262" width="544" height="56" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
    out += svgText(280, 294, "Sin retorno anual disponible", { anchor: "middle", fill: SVG.ink3, size: 10 });
  }

  wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Episodios de drawdown y retorno anual">
    ${out}
  </svg>`;
}

function renderTradesChart(ctx) {
  const wrap = document.getElementById("trades-chart-wrap");
  if (!wrap) return;
  const m = ctx.metrics || {};
  const dist = m.distribution_and_trades || {};
  const allSide = ctx.sideBreakdown?.all || {};
  const pnl = safeArr(ctx.trades).map((t) => Number(t.net_pnl)).filter(Number.isFinite);
  const nTrades = isNum(dist.n_trades) ? Number(dist.n_trades) : pnl.length;
  if (!nTrades && !pnl.length) {
    wrap.innerHTML = svgEmptyChart("Sin operaciones cerradas para analizar", 1040, 330);
    return;
  }

  const W = 1040;
  const H = 392;
  let out = "";
  out += svgText(8, 17, "Distribución de PnL por operación · colas y concentración", { fill: SVG.ink2, size: 11.5, weight: 500 });

  // Histograma (bloque izquierdo)
  const PX0 = 54;
  const PX1 = 604;
  const PY0 = 60;
  const PY1 = 214;
  out += svgText(8, 42, "PnL neto por operación ($)", { fill: SVG.ink3, size: 9.8 });
  if (pnl.length) {
    out += svgText(PX1, 42, `${pnl.length > 500 ? "últimas 500" : pnl.length} operaciones en muestra`, { anchor: "end", fill: SVG.ink4, size: 8.8 });
  }
  if (pnl.length >= 2) {
    let mn = Math.min(...pnl);
    let mx = Math.max(...pnl);
    if (mx - mn < 1e-9) { mn -= 1; mx += 1; }
    const pad = (mx - mn) * 0.06;
    mn -= pad;
    mx += pad;
    const nBins = clamp(Math.ceil(Math.sqrt(pnl.length) * 1.6), 8, 24);
    const hist = histogramBins(pnl, nBins);
    const xOf = (v) => PX0 + ((v - mn) / (mx - mn)) * (PX1 - PX0);
    const yOf = (c) => PY1 - (c / hist.maxCount) * (PY1 - PY0);
    const barW = (PX1 - PX0) / hist.bins.length;
    const barDrawW = Math.min(barW - 1.8, 46);
    [0, Math.round(hist.maxCount / 2), hist.maxCount].forEach((tick) => {
      const y = yOf(tick);
      out += `<line x1="${PX0}" y1="${y.toFixed(1)}" x2="${PX1}" y2="${y.toFixed(1)}" stroke="${tick === 0 ? "rgba(255,255,255,0.14)" : SVG.soft}"${tick ? ' stroke-dasharray="2,4"' : ""}/>`;
      out += svgText(PX0 - 8, y + 3.2, fmtAxisNum(tick), { anchor: "end", fill: SVG.ink3, size: 9, cls: "t-num" });
    });
    if (mn <= 0 && mx >= 0) {
      const xz = xOf(0);
      out += `<line x1="${xz.toFixed(1)}" y1="${PY0 - 2}" x2="${xz.toFixed(1)}" y2="${PY1}" stroke="rgba(255,255,255,0.2)" stroke-dasharray="2,3"/>`;
    }
    hist.bins.forEach((b, i) => {
      if (!b.count) return;
      const y = yOf(b.count);
      const h = Math.max(1.5, PY1 - y);
      const mid = (b.lo + b.hi) / 2;
      const fill = mid < 0 ? "rgba(226,92,103,0.55)" : "rgba(47,185,133,0.55)";
      out += `<rect x="${(PX0 + i * barW + (barW - barDrawW) / 2).toFixed(2)}" y="${y.toFixed(2)}" width="${Math.max(1, barDrawW).toFixed(2)}" height="${h.toFixed(2)}" rx="2" fill="${fill}"/>`;
    });
    niceTicks(mn, mx, 6).filter((t) => t >= mn && t <= mx).forEach((t) => {
      const x = xOf(t);
      out += `<line x1="${x.toFixed(1)}" y1="${PY1}" x2="${x.toFixed(1)}" y2="${PY1 + 4}" stroke="rgba(255,255,255,0.16)"/>`;
      out += svgText(x, PY1 + 17, fmtAxisNum(t), { anchor: "middle", fill: SVG.ink3, size: 8.8, cls: "t-num" });
    });
  } else {
    out += `<rect x="${PX0}" y="${PY0}" width="${PX1 - PX0}" height="${PY1 - PY0}" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
    out += svgText((PX0 + PX1) / 2, (PY0 + PY1) / 2, "Sin muestra de operaciones para el histograma", { anchor: "middle", fill: SVG.ink3, size: 10.5 });
  }

  // Panel de estadísticos de trades
  const SX = 626;
  const SW = 184;
  out += `<rect x="${SX}" y="34" width="${SW}" height="198" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
  const statRows = [
    ["Operaciones", fmtInt(nTrades)],
    ["Win rate", fmtPct(dist.win_rate, 1)],
    ["Profit factor", fmtNum(dist.profit_factor, 2)],
    ["Expectancy", fmtMoney(dist.expectancy_per_trade)],
    ["Kelly / ½ Kelly", `${fmtNum(dist.kelly_fraction, 2)} / ${fmtNum(dist.half_kelly, 2)}`],
    ["Racha G / P", `${fmtNum(dist.max_consecutive_wins, 0)} / ${fmtNum(dist.max_consecutive_losses, 0)}`],
    ["Barras G / P", `${fmtNum(dist.avg_bars_held_wins, 0)} / ${fmtNum(dist.avg_bars_held_losses, 0)}`],
    ["Mayor ganancia", fmtMoney(dist.largest_win)],
    ["Mayor pérdida", fmtMoney(dist.largest_loss)],
    ["SQN", fmtNum(dist.sqn, 2)],
  ];
  statRows.forEach(([label, val], i) => {
    const y = 52 + i * 17.6;
    out += svgText(SX + 11, y, label, { fill: SVG.ink3, size: 9 });
    out += svgText(SX + SW - 11, y, val, { anchor: "end", fill: SVG.ink1, size: 9.4, weight: 500, cls: "t-num" });
  });

  out += `<line x1="8" y1="244" x2="${W - 8}" y2="244" stroke="${SVG.soft}"/>`;

  // Colas / robustez del PnL (bloque inferior izquierdo)
  const totalNet = isNum(allSide.net_pnl) ? Number(allSide.net_pnl) : pnl.length ? sum(pnl) : null;
  const exTop = isNum(dist.net_pnl_ex_top5_trades) ? Number(dist.net_pnl_ex_top5_trades) : null;
  const exTopBottom = isNum(dist.net_pnl_ex_top_bottom5_trades) ? Number(dist.net_pnl_ex_top_bottom5_trades) : null;
  out += svgText(8, 266, "Colas: PnL neto y dependencia de outliers", { fill: SVG.ink3, size: 9.8, weight: 500 });
  const tailRows = [
    ["Neto total", totalNet],
    ["Sin top 5%", exTop],
    ["Sin top/bottom 5%", exTopBottom],
  ];
  const tailVals = tailRows.map((r) => r[1]).filter(isNum).map(Number);
  let tLo = Math.min(0, ...tailVals);
  let tHi = Math.max(0, ...tailVals);
  if (Math.abs(tHi - tLo) < 1e-9) { tLo = -1; tHi = 1; }
  const tPad = (tHi - tLo) * 0.05;
  tLo -= tPad;
  tHi += tPad;
  const TX0 = 152;
  const TX1 = 532;
  const tX = (v) => TX0 + ((v - tLo) / (tHi - tLo)) * (TX1 - TX0);
  const tZero = tX(0);
  out += `<line x1="${tZero.toFixed(1)}" y1="278" x2="${tZero.toFixed(1)}" y2="348" stroke="rgba(255,255,255,0.2)"/>`;
  tailRows.forEach(([label, val], i) => {
    const y = 292 + i * 26;
    out += svgText(8, y + 3, label, { fill: SVG.ink3, size: 9.2 });
    out += `<rect x="${TX0}" y="${y - 4}" width="${TX1 - TX0}" height="10" rx="5" fill="${SVG.track}"/>`;
    if (isNum(val)) {
      const xv = tX(Number(val));
      const x = Math.min(tZero, xv);
      const w = Math.max(1.5, Math.abs(xv - tZero));
      out += `<rect x="${x.toFixed(1)}" y="${y - 4}" width="${w.toFixed(1)}" height="10" rx="5" fill="${Number(val) >= 0 ? SVG.pass : SVG.fail}"/>`;
    }
    out += svgText(628, y + 3, val === null ? "—" : fmtMoney(val), { anchor: "end", fill: !isNum(val) ? SVG.ink4 : Number(val) >= 0 ? SVG.pass : SVG.fail, size: 9.4, weight: 600, cls: "t-num" });
  });
  out += svgText(8, 374, "En rojo si el neto deja de ser positivo al quitar las colas", { fill: SVG.ink4, size: 8.4 });

  // Pareto top 5% (bloque inferior derecho)
  const share = isNum(dist.top_5pct_pnl_share) ? clamp(Number(dist.top_5pct_pnl_share), 0, 1.5) : null;
  const shareCol = share === null ? SVG.ink4 : share > 0.5 ? SVG.warn : SVG.signal;
  const PCX = 656;
  const PCW = W - 8 - PCX;
  out += `<rect x="${PCX}" y="252" width="${PCW}" height="118" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
  out += svgText(PCX + 14, 271, "CONCENTRACIÓN DE PARETO", { fill: SVG.ink3, size: 8.8 });
  out += svgText(PCX + 14, 302, share === null ? "—" : fmtPct(share, 1), { fill: shareCol, size: 24, weight: 600, cls: "t-num" });
  out += svgText(PCX + 116, 291, "del bruto ganador viene", { fill: SVG.ink3, size: 8.8 });
  out += svgText(PCX + 116, 304, "del top 5% de las operaciones", { fill: SVG.ink3, size: 8.8 });
  const barX = PCX + 14;
  const barW = PCW - 28;
  out += `<rect x="${barX}" y="316" width="${barW}" height="9" rx="4.5" fill="${SVG.track}"/>`;
  if (share !== null) {
    const w = clamp(share, 0, 1) * barW;
    out += `<rect x="${barX}" y="316" width="${Math.max(1.5, w).toFixed(1)}" height="9" rx="4.5" fill="${shareCol}"/>`;
  }
  const midX = barX + barW * 0.5;
  out += `<line x1="${midX}" y1="313" x2="${midX}" y2="328" stroke="${SVG.ink1}" stroke-width="1" stroke-dasharray="2,2" opacity="0.55"/>`;
  out += svgText(barX, 346, `Top 5%: ${fmtInt(Math.ceil(nTrades * 0.05))} de ${fmtInt(nTrades)} operaciones`, { fill: SVG.ink3, size: 8.6, cls: "t-num" });
  out += svgText(barX + barW, 346, share === null ? "Sin ganancias brutas positivas" : share > 0.5 ? "Dependencia alta (>50% marca)" : "Dependencia moderada", { anchor: "end", fill: share !== null && share > 0.5 ? SVG.warn : SVG.ink4, size: 8.4 });

  wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Distribución de PnL y concentración de operaciones">
    ${out}
  </svg>`;
}

function renderSideBreakdownChart(ctx) {
  const wrap = document.getElementById("side-chart-wrap");
  if (!wrap) return;
  const bd = ctx.sideBreakdown || {};
  const all = bd.all || {};
  const lng = bd.long || {};
  const sht = bd.short || {};
  const totalN = Number(all.n_trades) || 0;
  if (!totalN) {
    wrap.innerHTML = svgEmptyChart("Sin operaciones cerradas para el desglose direccional", 560, 330);
    return;
  }
  const W = 560;
  const H = 352;
  const CW = 266;
  const CH = 142;
  let out = "";
  out += svgText(8, 17, `Desglose direccional · ${fmtInt(totalN)} operaciones cerradas`, { fill: SVG.ink2, size: 10.5, weight: 500 });
  out += svgText(8, 32, "Escalas por métrica · Total, Long y Short comparten eje en cada tarjeta", { fill: SVG.ink4, size: 8.6 });

  const sides = [
    { name: "Total", col: SVG.signal, obj: all },
    { name: "Long", col: SVG.pass, obj: lng },
    { name: "Short", col: SVG.warn, obj: sht },
  ];

  const cards = [
    {
      title: "PnL neto ($)",
      field: "net_pnl",
      signed: true,
      fmt: (v) => fmtMoney(v),
      valCol: (v) => (v === null ? SVG.ink4 : v >= 0 ? SVG.pass : SVG.fail),
      barCol: (v) => (v >= 0 ? SVG.pass : SVG.fail),
    },
    {
      title: "Win rate (%)",
      field: "win_rate",
      signed: false,
      fmt: (v) => fmtPct(v, 1),
      scaleMin: 1,
      valCol: () => SVG.ink1,
      barCol: (v, i) => sides[i].col,
    },
    {
      title: "Profit factor (x)",
      field: "profit_factor",
      signed: false,
      fmt: (v) => fmtNum(v, 2),
      scaleMin: 2,
      refLine: 1,
      refLabel: "1.0",
      valCol: () => SVG.ink1,
      barCol: (v, i) => sides[i].col,
    },
    {
      title: "Costes totales ($)",
      field: "total_costs",
      signed: false,
      fmt: (v) => fmtMoney(v),
      valCol: () => SVG.ink2,
      barCol: (v, i) => sides[i].col,
    },
  ];

  cards.forEach((card, ci) => {
    const cx = 6 + (ci % 2) * (CW + 16);
    const cy = 44 + Math.floor(ci / 2) * (CH + 14);
    out += `<rect x="${cx}" y="${cy}" width="${CW}" height="${CH}" rx="8" fill="${SVG.box}" stroke="${SVG.grid}"/>`;
    out += svgText(cx + 12, cy + 21, card.title, { fill: SVG.ink2, size: 10.3, weight: 500 });
    const BX0 = cx + 88;
    const BX1 = cx + 190;
    const BW = BX1 - BX0;
    const vals = sides.map((s) => (isNum(s.obj[card.field]) ? Number(s.obj[card.field]) : null));
    const nums = vals.filter((v) => v !== null);
    let lo;
    let hi;
    if (card.signed) {
      lo = Math.min(0, ...nums);
      hi = Math.max(0, ...nums);
      if (Math.abs(hi - lo) < 1e-9) { lo = -1; hi = 1; }
      const pad = (hi - lo) * 0.04;
      lo -= pad;
      hi += pad;
    } else {
      lo = 0;
      hi = Math.max(card.scaleMin || 0, ...nums, 1e-9) * 1.06;
    }
    const xOf = (v) => BX0 + ((v - lo) / (hi - lo)) * BW;
    if (card.refLine !== undefined) {
      const rx = xOf(card.refLine);
      out += `<line x1="${rx.toFixed(1)}" y1="${cy + 34}" x2="${rx.toFixed(1)}" y2="${cy + CH - 14}" stroke="${SVG.ink2}" stroke-width="1" stroke-dasharray="2,2" opacity="0.5"/>`;
      out += svgText(rx, cy + CH - 4, card.refLabel, { anchor: "middle", fill: SVG.ink4, size: 7.8, cls: "t-num" });
    }
    sides.forEach((s, i) => {
      const rowY = cy + 50 + i * 28;
      const val = vals[i];
      const count = isNum(s.obj.n_trades) ? Number(s.obj.n_trades) : null;
      out += svgText(cx + 12, rowY + 3, `${s.name}${count !== null ? ` ${fmtInt(count)}` : ""}`, { fill: SVG.ink3, size: 9 });
      out += `<rect x="${BX0}" y="${rowY - 4}" width="${BW}" height="10" rx="4" fill="${SVG.track}"/>`;
      if (val !== null) {
        if (card.signed) {
          const zero = xOf(0);
          const xv = xOf(val);
          const x = Math.min(zero, xv);
          const w = Math.max(1.5, Math.abs(xv - zero));
          out += `<rect x="${x.toFixed(1)}" y="${rowY - 4}" width="${Math.min(BW, w).toFixed(1)}" height="10" rx="4" fill="${card.barCol(val, i)}"/>`;
        } else {
          const w = clamp((xOf(val) - BX0), 0, BW);
          if (w > 0.2) {
            out += `<rect x="${BX0}" y="${rowY - 4}" width="${Math.max(1.5, w).toFixed(1)}" height="10" rx="4" fill="${card.barCol(val, i)}"/>`;
          }
        }
      }
      out += svgText(cx + CW - 10, rowY + 3, val === null ? "—" : card.fmt(val), { anchor: "end", fill: card.valCol(val), size: 8.9, weight: 600, cls: "t-num" });
    });
  });

  wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Desglose direccional Total, Long y Short">
    ${out}
  </svg>`;
}

/* ===== part_05_load_experiment.js ===== */
async function loadExperiment(expId) {
  const exportBtn = document.getElementById("btn-export-html");
  const csvBtn = document.getElementById("btn-export-csv");
  const cloneBtn = document.getElementById("btn-clone-exp");
  const stamp = document.getElementById("rep-verdict-stamp");
  const metaLine = document.getElementById("rep-exp-id");

  if (!expId) {
    state.selectedExpId = null;
    state.selectedExpData = null;
    document.getElementById("report-empty").hidden = false;
    document.getElementById("report-content").hidden = true;
    stamp.hidden = true;
    metaLine.hidden = true;
    setLinkDisabled(exportBtn, true);
    setLinkDisabled(csvBtn, true);
    cloneBtn.disabled = true;
    cloneBtn.classList.add("is-disabled");
    return;
  }

  state.selectedExpId = expId;
  document.getElementById("exp-selector").value = expId;
  setLinkDisabled(exportBtn, false, `/api/experiments/${encodeURIComponent(expId)}/report`, `${expId}_reporte.html`);
  setLinkDisabled(csvBtn, false, `/api/experiments/${encodeURIComponent(expId)}/trades.csv`, `${expId}_trades.csv`);
  cloneBtn.disabled = false;
  cloneBtn.classList.remove("is-disabled");

  document.querySelectorAll(".recent-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.expId === expId);
  });

  let data;
  try {
    data = await apiGet(`/api/experiments/${encodeURIComponent(expId)}`);
  } catch (err) {
    showToast(`No se pudo cargar el experimento: ${err.message}`, true);
    return;
  }
  state.selectedExpData = data;
  document.getElementById("report-empty").hidden = true;
  document.getElementById("report-content").hidden = false;

  const config = data.config || {};
  const manifest = data.manifest || {};
  const metrics = data.metrics || {};
  const validation = data.validation || {};
  const charts = safeArr(data.charts);
  const equitySeries = safeArr(data.equity_series);
  const monthlyReturns = safeArr(data.monthly_returns);
  const sideBreakdown = data.side_breakdown || {};
  const tradesCount = data.trades_count ?? 0;
  const verdict = manifest.verdict || "FAIL";
  const vClass = verdict === "PASS" ? "pass" : "fail";

  document.getElementById("rep-eyebrow").textContent =
    `TRIAL #${manifest.trial_id ?? "?"} · N_TRIALS=${manifest.n_trials_strategy ?? "?"} · FASE ${String(manifest.phase || "dev").toUpperCase()}`;
  document.getElementById("rep-title").textContent = config.experiment_name || expId;

  stamp.textContent = verdict;
  stamp.className = `verdict-stamp ${vClass}`;
  stamp.hidden = false;

  metaLine.textContent =
    `${expId}  ·  SHA ${String(manifest.data_sha256 || "").slice(0, 12)}  ·  git ${manifest.git_commit || "no-git"}  ·  seed ${manifest.random_seed}`;
  metaLine.hidden = false;

  document.getElementById("rep-hypothesis").textContent = config.hypothesis || "—";
  document.getElementById("rep-tags").innerHTML = [
    `estrategia:${config.strategy_name}`,
    `mercado:${config.market_profile}`,
    `símbolos:${(config.symbols || []).join(",")}`,
    `sizing:${config.sizing_mode}`,
    `datos:${manifest.data_source || "local"}`,
  ]
    .map((t) => `<span>${escapeHtml(t)}</span>`)
    .join("");

  const ra = metrics.risk_adjusted || {};
  const perf = metrics.performance || {};
  const risk = metrics.risk || {};
  const dist = metrics.distribution_and_trades || {};

  // KPI Strip (solo titulares; el detalle vive en los gráficos)
  const retEl = document.getElementById("hero-return");
  retEl.textContent = fmtPct(perf.total_return, 2);
  retEl.className = `kpi-val mono ${perf.total_return > 0 ? "pos" : perf.total_return < 0 ? "neg" : ""}`;
  document.getElementById("hero-cagr").textContent = `CAGR ${fmtPct(perf.cagr, 2)}`;

  const srEl = document.getElementById("hero-sharpe");
  srEl.textContent = fmtNum(ra.sharpe, 2);
  srEl.className = `kpi-val mono ${ra.sharpe > 0 ? "pos" : ra.sharpe < 0 ? "neg" : ""}`;
  document.getElementById("hero-sharpe-ci").textContent =
    `IC95% [${fmtNum(ra.sharpe_ci_95_low, 2)}, ${fmtNum(ra.sharpe_ci_95_high, 2)}]`;

  const mddEl = document.getElementById("hero-mdd");
  const mddVal = Number(risk.max_drawdown_pct);
  const mddLimit = Number(config.pass_fail_criteria?.max_drawdown_limit ?? 0.35);
  mddEl.textContent = fmtPct(risk.max_drawdown_pct, 2);
  mddEl.className = `kpi-val mono ${
    Number.isFinite(mddVal) && Math.abs(mddVal) > mddLimit
      ? "neg"
      : Number.isFinite(mddVal) && Math.abs(mddVal) >= mddLimit * 0.75
        ? "warn"
        : ""
  }`;
  document.getElementById("hero-mdd-limit").textContent =
    `Límite ${fmtPct(mddLimit, 0)} · ${risk.max_drawdown_duration_bars ?? 0} barras`;

  const pfEl = document.getElementById("hero-pf");
  pfEl.textContent = fmtNum(dist.profit_factor, 2);
  pfEl.className = `kpi-val mono ${dist.profit_factor >= 1.2 ? "pos" : dist.profit_factor < 1 ? "neg" : ""}`;
  document.getElementById("hero-expectancy").textContent =
    `Exp/trade ${fmtMoney(dist.expectancy_per_trade)}`;

  document.getElementById("hero-trades-count").textContent = `${dist.n_trades ?? 0}`;
  document.getElementById("hero-trades").textContent =
    `Win Rate ${fmtPct(dist.win_rate, 1)} · W/L ${fmtNum(dist.win_loss_ratio, 2)}`;

  // Gates & subtab counters
  const checks = manifest.checks || {};
  const checkEntries = Object.entries(checks);
  const passedChecks = checkEntries.filter(([, ok]) => ok).length;
  document.getElementById("subtab-gates-count").textContent = `${passedChecks}/${checkEntries.length}`;
  document.getElementById("subtab-charts-count").textContent = `${charts.length}`;
  document.getElementById("subtab-trades-count").textContent = `${tradesCount}`;

  document.getElementById("rep-gates").innerHTML = checkEntries
    .map(
      ([k, ok]) =>
        `<span class="gate-pill ${ok ? "pass" : "fail"}">${ok ? "✓" : "✕"} ${escapeHtml(GATE_LABELS[k] || k)}</span>`
    )
    .join("");

  document.getElementById("survivorship-banner").hidden = !manifest.survivorship_warning;

  // Resumen 100% gráficos (sin tablas ni KV de métricas)
  const chartCtx = {
    metrics,
    returnsPct: safeArr(data.period_returns_pct),
    benchmarkPoints: safeArr(data.benchmark_points),
    equitySeries,
    monthlyReturns,
    trades: safeArr(data.trades),
    sideBreakdown,
  };
  renderInteractiveEquityChart(equitySeries);
  renderMonthlyHeatmap(monthlyReturns);
  renderRiskChart(chartCtx);
  renderRatiosChart(chartCtx);
  renderBenchmarkChart(chartCtx);
  renderDrawdownYearChart(chartCtx);
  renderTradesChart(chartCtx);
  renderSideBreakdownChart(chartCtx);

  renderStressOverview(data);
  renderValidationCards(validation, manifest, config);
  renderChartGallery();
  renderTradesTable();
}

/* ===== old_validation_gallery.js ===== */
function renderValidationCards(validation, manifest = {}, config = {}) {
  const grid = document.getElementById("validation-grid");
  if (!validation || Object.keys(validation).length === 0) {
    grid.innerHTML = `<div class="val-card"><span class="val-card-title">Fase Holdout</span><span class="val-card-sub">Evaluación única en el Holdout Vault (sin re-optimización).</span></div>`;
    return;
  }

  const checks = manifest.checks || {};
  const crit = config.pass_fail_criteria || {};
  const ct = validation.coin_toss || {};
  const sens = validation.parameter_sensitivity || {};
  const mc = validation.monte_carlo || {};
  const wf = validation.walk_forward || {};
  const pbo = validation.pbo || {};
  const dsr = validation.dsr || {};
  const fric = validation.friction_2x || {};
  const out = validation.outliers || {};
  const sf = validation.silent_failure?.results?.drop_10pct || {};
  const reg = validation.regimes || {};
  const gmm = validation.regimes_gmm || {};
  const gmmReg = gmm.regimes || {};
  const qualityMap = validation.data_quality || {};
  const qSym = Object.keys(qualityMap).find((k) => qualityMap[k]?.available);
  const dq = qSym ? qualityMap[qSym] : {};
  const tl = validation.timing_latency?.forward_latency || {};
  const cheat = validation.timing_latency?.lookahead_cheat_sanity_check || {};

  const clampPct = (v) => Math.max(0, Math.min(100, Number(v) || 0));
  const statusOf = (flag) => (flag === true ? "pass" : flag === false ? "fail" : "neutral");

  const ctLimit = crit.min_coin_toss_percentile ?? 95;
  const pboLimit = crit.max_pbo ?? 0.3;
  const dsrLimit = crit.min_dsr ?? 0.95;
  const wfLimit = crit.min_wf_oos_is_ratio ?? 0.5;

  const cards = [
    {
      title: "Coin Toss (Nulo)",
      main: `${fmtNum(ct.percentile_rank, 1)}%`,
      sub: `p=${fmtNum(ct.p_value, 3)} · meta ≥${fmtNum(ctLimit, 0)}% · n=${ct.n_simulations ?? "—"}`,
      status: statusOf(checks.coin_toss_p95),
      bar: { value: clampPct(ct.percentile_rank), mark: clampPct(ctLimit) },
    },
    {
      title: "PBO (CSCV)",
      main: fmtPct(pbo.pbo, 1),
      sub: `límite ≤${fmtPct(pboLimit, 0)} · ${pbo.n_combinations ?? 0} comb. · ${pbo.n_configs ?? 0} configs`,
      status: statusOf(checks.pbo_limit),
      bar: { value: clampPct((pbo.pbo ?? 0) * 100), mark: clampPct(pboLimit * 100) },
    },
    {
      title: "DSR (N_trials)",
      main: fmtNum(dsr.dsr, 3),
      sub: `meta ≥${fmtNum(dsrLimit, 2)} · N=${dsr.n_trials ?? "—"} · SR*=${fmtNum(dsr.expected_max_sr_annual, 2)}`,
      status: statusOf(checks.dsr_limit),
      bar: { value: clampPct((dsr.dsr ?? 0) * 100), mark: clampPct(dsrLimit * 100) },
    },
    {
      title: "Purged Walk-Forward",
      main: `${fmtNum(wf.oos_is_ratio, 2)}x`,
      sub: `meta ≥${fmtNum(wfLimit, 2)}x · OOS SR=${fmtNum(wf.mean_oos_sharpe, 2)} · +${fmtNum(wf.pct_positive_oos, 0)}%`,
      status: statusOf(checks.wf_ratio),
      bar: { value: clampPct(((wf.oos_is_ratio ?? 0) / 1.5) * 100), mark: clampPct((wfLimit / 1.5) * 100) },
    },
    {
      title: "Fricción 2x",
      main: fric.survives ? "SOBREVIVE" : "CAE",
      sub: `Ret=${fmtPct(fric.total_return, 2)} · SR=${fmtNum(fric.sharpe, 2)}`,
      status: statusOf(checks.friction_2x !== undefined ? checks.friction_2x : fric.survives),
    },
    {
      title: "Sensibilidad (Meseta)",
      main: fmtNum(sens.plateau_ratio, 2),
      sub: `SR vecinos=${fmtNum(sens.neighbor_mean_sharpe, 2)} vs base=${fmtNum(sens.base_sharpe, 2)}`,
      status: "neutral",
    },
    {
      title: "Latencia (Timing)",
      main: `SR ${fmtNum(tl["lag_+1"]?.sharpe, 2)}`,
      sub: `+0:${fmtNum(tl["lag_+0"]?.sharpe, 2)} · +2:${fmtNum(tl["lag_+2"]?.sharpe, 2)} · cheat(-1):${fmtNum(cheat.sharpe, 2)}`,
      status: "neutral",
    },
    {
      title: "Monte Carlo MDD p95",
      main: fmtPct(mc.mdd_p95, 1),
      sub: `Observado=${fmtPct(mc.observed_mdd, 1)} · Ruina=${fmtPct(mc.prob_ruin, 2)}`,
      status: "neutral",
    },
    {
      title: "Silent failure (-10%)",
      main: fmtPct(sf.median_return, 2),
      sub: `p5=${fmtPct(sf.p5_return, 2)} · Rentable ${fmtNum(sf.pct_profitable, 0)}%`,
      status: "neutral",
    },
    {
      title: "Sin outliers (±5%)",
      main: fmtPct(out.trimmed_both_return, 2),
      sub: `Sin top 5%=${fmtPct(out.without_top_winners_return, 2)}`,
      status: "neutral",
    },
    {
      title: "Regímenes (causal)",
      main: `SR ${fmtNum(reg.alcista?.sharpe, 2)}`,
      sub: `Alc: ${fmtPct(reg.alcista?.total_return, 1)} · Baj: ${fmtPct(reg.bajista?.total_return, 1)} · Lat: ${fmtPct(reg.lateral?.total_return, 1)}`,
      status: "neutral",
    },
    {
      title: "Regímenes GMM (ML)",
      main: `SR on ${fmtNum(gmmReg.risk_on?.sharpe, 2)} · off ${fmtNum(gmmReg.risk_off?.sharpe, 2)}`,
      sub: gmm.available
        ? `k=${fmtNum(gmm.n_components, 0)} · BIC=${fmtNum(gmm.bic, 0)} · neutral ${fmtNum(gmmReg.neutral?.share_pct, 0)}%`
        : (gmm.reason || "No disponible"),
      status: "neutral",
    },
    {
      title: "Calidad de datos (ADF / LB / IF)",
      main: `${dq.n_outliers_if ?? 0} outliers IF (${fmtNum(dq.outlier_share_pct, 1)}%)`,
      sub: dq.available
        ? `${qSym}: ADF ret p=${fmtNum(dq.adf_returns_pvalue, 3)} · LB p=${fmtNum(dq.ljung_box_pvalue, 3)} · JB p=${fmtNum(dq.jarque_bera_pvalue, 3)}`
        : (dq.reason || "Sin diagnóstico"),
      status: "neutral",
    },
  ];

  grid.innerHTML = cards
    .map((c) => {
      const barHtml = c.bar
        ? `<div class="threshold-bar" aria-hidden="true">
             <span class="threshold-fill ${c.status}" style="width:${c.bar.value.toFixed(1)}%"></span>
             <span class="threshold-mark" style="left:${c.bar.mark.toFixed(1)}%"></span>
           </div>`
        : "";
      const tag =
        c.status === "pass"
          ? `<span class="val-state pass">✓ PASS</span>`
          : c.status === "fail"
            ? `<span class="val-state fail">✕ FAIL</span>`
            : "";
      return `
      <div class="val-card ${c.status}">
        <div class="val-card-head">
          <span class="val-card-title">${escapeHtml(c.title)}</span>
          ${tag}
        </div>
        <span class="val-card-main">${escapeHtml(c.main)}</span>
        ${barHtml}
        <span class="val-card-sub">${escapeHtml(c.sub)}</span>
      </div>`;
    })
    .join("");
}

/* ===== part_09_stress_overview.js ===== */
/* Resumen de 16 pruebas de estrés. Solo frontend: usa datos que ya devuelve /api/experiments/{id}.
   official = clave de manifest.checks: esas 7 deciden el veredicto PASS/FAIL. Las otras 9 son orientativas. */
const STRESS_GROUPS = [
  ["luck", "Suerte", "¿Fue habilidad o azar?"],
  ["fit", "Sobreajuste", "¿Funciona fuera de los datos con los que se ajustó?"],
  ["risk", "Riesgo", "¿La ganancia compensa el riesgo asumido?"],
  ["real", "Mundo real", "¿Aguanta costes, retrasos y otros mercados?"],
];

/* Umbrales de las pruebas orientativas (editar aquí). Los oficiales vienen del pre-registro. */
const STRESS_LIMITS = {
  neighborsPositivePct: 80,
  ratiosNeeded: 3,
  ratios: { Sortino: 1, Calmar: 0.5, Omega: 1.2, SQN: 1.6 },
  regimesNeeded: 2,
};

function buildStressTests(data) {
  const val = data.validation || {};
  const checks = data.manifest?.checks || {};
  const crit = data.config?.pass_fail_criteria || {};
  const m = data.metrics || {};
  const ra = m.risk_adjusted || {};
  const dist = m.distribution_and_trades || {};
  const ct = val.coin_toss || {};
  const out = val.outliers || {};
  const drop = val.silent_failure?.results || {};
  const wf = val.walk_forward || {};
  const pbo = val.pbo || {};
  const dsr = val.dsr || {};
  const mc = val.monte_carlo || {};
  const fric = val.friction_2x || {};
  const lag = val.timing_latency?.forward_latency || {};
  const reg = val.regimes || {};

  const official = (key) => (checks[key] === true ? "pass" : checks[key] === false ? "fail" : "na");
  const judge = (known, ok) => (!known ? "na" : ok ? "pass" : "fail");

  const grid = safeArr(val.heatmap_2d?.z).map(safeArr);
  const cells = grid.flat().filter(isNum);
  const goodPct = cells.length ? (cells.filter((v) => v > 0).length / cells.length) * 100 : null;

  const ratios = Object.entries({ Sortino: ra.sortino, Calmar: ra.calmar, Omega: ra.omega, SQN: dist.sqn }).map(
    ([label, value]) => ({ label, value, min: STRESS_LIMITS.ratios[label], ok: isNum(value) && value >= STRESS_LIMITS.ratios[label] })
  );
  const ratiosOk = ratios.filter((r) => r.ok).length;

  const regimes = [["Alcista", reg.alcista], ["Lateral", reg.lateral], ["Bajista", reg.bajista]]
    .filter(([, r]) => isNum(r?.total_return))
    .map(([label, r]) => ({ label, value: r.total_return }));
  const regimesOk = regimes.filter((r) => r.value > 0).length;

  // La API envía como máximo las últimas 500 operaciones: con más, el reparto por activo sería parcial.
  const trades = safeArr(data.trades);
  const complete = trades.length > 0 && trades.length === data.trades_count;
  const bySymbol = safeArr(data.config?.symbols).map((label) => ({
    label,
    value: sum(trades.filter((t) => t.symbol === label).map((t) => Number(t.net_pnl) || 0)),
  }));
  const spread = complete && bySymbol.length > 1;
  const withoutBest = spread ? sum(bySymbol.map((s) => s.value)) - Math.max(...bySymbol.map((s) => s.value)) : null;

  const ddLimit = crit.max_drawdown_limit ?? 0.35;
  const mdd = m.risk?.max_drawdown_pct;
  const minTrades = crit.min_trades ?? 30;

  return [
    {
      id: "sample", group: "luck", official: "min_trades", status: official("min_trades"),
      title: "Tamaño de muestra", question: "¿Hay operaciones suficientes para sacar conclusiones?",
      main: fmtInt(dist.n_trades), rule: `mínimo ${minTrades} operaciones`,
      viz: stressBar(dist.n_trades, minTrades, minTrades * 3),
    },
    {
      id: "coin", group: "luck", official: "coin_toss_p95", status: official("coin_toss_p95"),
      title: "Lanzar una moneda", question: "¿Gana a entradas al azar con la misma exposición?",
      main: isNum(ct.percentile_rank) ? `${fmtNum(ct.percentile_rank, 1)}%` : "—",
      rule: `supera al menos al ${fmtNum(crit.min_coin_toss_percentile ?? 95, 0)}% de ${fmtInt(ct.n_simulations)}`,
      viz: stressBar(ct.percentile_rank, crit.min_coin_toss_percentile ?? 95, 100),
    },
    {
      id: "noluck", group: "luck", status: judge(isNum(out.n_trimmed_each_side), out.without_top_winners_return > 0),
      title: "Sin golpes de suerte", question: "¿Sigue ganando sin su mejor 5% de operaciones?",
      main: isNum(out.n_trimmed_each_side) ? fmtPct(out.without_top_winners_return) : "—", rule: "retorno mayor que 0",
      viz: stressColumns([["Todas", out.base_return], ["Sin top 5%", out.without_top_winners_return]], fmtPct),
    },
    {
      id: "missed", group: "luck", status: judge(isNum(drop.drop_10pct?.p5_return), drop.drop_10pct?.p5_return > 0),
      title: "Operaciones perdidas", question: "¿Y si se te escapa un 10% de las operaciones?",
      main: fmtPct(drop.drop_10pct?.p5_return), rule: "caso malo (p5) mayor que 0",
      viz: stressColumns([["−5%", drop.drop_5pct?.p5_return], ["−10%", drop.drop_10pct?.p5_return], ["−20%", drop.drop_20pct?.p5_return]], fmtPct),
    },
    {
      id: "neighbors", group: "fit", status: judge(cells.length > 1, goodPct >= STRESS_LIMITS.neighborsPositivePct),
      title: "Parámetros vecinos", question: "¿Funciona también con ajustes parecidos (±20%)?",
      main: cells.length ? `${cells.filter((v) => v > 0).length} de ${cells.length}` : "—",
      rule: `al menos ${STRESS_LIMITS.neighborsPositivePct}% con Sharpe mayor que 0`,
      viz: stressHeat(grid),
    },
    {
      id: "walk", group: "fit", official: "wf_ratio", status: official("wf_ratio"),
      title: "Walk-forward", question: "¿Rinde en tramos futuros que no había visto?",
      main: isNum(wf.oos_is_ratio) ? `${fmtNum(wf.oos_is_ratio, 2)}x` : "—",
      rule: `nuevo / conocido ≥ ${fmtNum(crit.min_wf_oos_is_ratio ?? 0.5, 2)}x`,
      viz: stressColumns(safeArr(wf.windows).map((w) => [`T${w.window}`, w.oos_sharpe]), fmtNum),
    },
    {
      id: "pbo", group: "fit", official: "pbo_limit", status: official("pbo_limit"),
      title: "Prob. de sobreajuste (PBO)", question: "¿El mejor ajuste ganó por casualidad?",
      main: fmtPct(pbo.pbo, 0), rule: `máximo ${fmtPct(crit.max_pbo ?? 0.3, 0)}`,
      viz: stressBar(pbo.pbo, crit.max_pbo ?? 0.3, 1),
    },
    {
      id: "dsr", group: "fit", official: "dsr_limit", status: official("dsr_limit"),
      title: "Sharpe corregido (DSR)", question: "¿Es bueno contando todos los intentos hechos?",
      main: fmtNum(dsr.dsr, 2), rule: `mínimo ${fmtNum(crit.min_dsr ?? 0.95, 2)} · intentos: ${fmtInt(dsr.n_trials)}`,
      viz: stressBar(dsr.dsr, crit.min_dsr ?? 0.95, 1),
    },
    {
      id: "monte", group: "risk", status: judge(isNum(mc.mdd_p95) && mc.n_simulations > 0, Math.abs(mc.mdd_p95) <= ddLimit),
      title: "Monte Carlo", question: "¿Qué caída puede venir si cambia el orden de los días?",
      main: fmtPct(mc.mdd_p95, 1), rule: `caso malo (p95) dentro del ${fmtPct(ddLimit, 0)}`,
      viz: stressBar(Math.abs(mc.mdd_p95), ddLimit, ddLimit * 1.5),
    },
    {
      id: "sharpe", group: "risk", status: judge(isNum(ra.sharpe_ci_95_low), ra.sharpe_ci_95_low > 0),
      title: "Ratio de Sharpe", question: "¿Es positivo incluso en su estimación baja?",
      main: fmtNum(ra.sharpe, 2), rule: "todo el intervalo 95% sobre 0",
      viz: stressRange(ra.sharpe_ci_95_low, ra.sharpe, ra.sharpe_ci_95_high),
    },
    {
      id: "ratios", group: "risk", status: judge(ratios.every((r) => isNum(r.value)), ratiosOk >= STRESS_LIMITS.ratiosNeeded),
      title: "Otras medidas de riesgo", question: "¿Coinciden otras formas de ajustar por riesgo?",
      main: ratios.some((r) => isNum(r.value)) ? `${ratiosOk} de ${ratios.length}` : "—",
      rule: `al menos ${STRESS_LIMITS.ratiosNeeded} sobre su mínimo`,
      viz: stressChips(ratios),
    },
    {
      id: "drawdown", group: "risk", official: "max_drawdown", status: official("max_drawdown"),
      title: "Caída máxima", question: "¿La peor caída fue soportable?",
      main: fmtPct(mdd, 1), rule: `límite ${fmtPct(ddLimit, 0)}`,
      viz: stressBar(Math.abs(mdd), ddLimit, ddLimit * 1.5),
    },
    {
      id: "costs", group: "real", official: "friction_2x", status: official("friction_2x"),
      title: "Costes dobles", question: "¿Sobrevive si comisiones y slippage se duplican?",
      main: fmtPct(fric.total_return), rule: "retorno y Sharpe mayores que 0",
      viz: stressColumns([["Costes ×1", m.performance?.total_return], ["Costes ×2", fric.total_return]], fmtPct),
    },
    {
      id: "delay", group: "real", status: judge(isNum(lag["lag_+1"]?.sharpe), lag["lag_+1"]?.sharpe > 0),
      title: "Entrar tarde", question: "¿Y si la orden llega una barra después?",
      main: isNum(lag["lag_+1"]?.sharpe) ? `SR ${fmtNum(lag["lag_+1"].sharpe, 2)}` : "—", rule: "Sharpe mayor que 0 con +1 barra",
      viz: stressColumns([0, 1, 2, 3].map((k) => [`+${k}`, lag[`lag_+${k}`]?.sharpe]), fmtNum),
    },
    {
      id: "regimes", group: "real", status: judge(regimes.length === 3, regimesOk >= STRESS_LIMITS.regimesNeeded),
      title: "Tipos de mercado", question: "¿Gana cuando el mercado sube, baja o no se mueve?",
      main: regimes.length ? `${regimesOk} de ${regimes.length}` : "—",
      rule: `gana en al menos ${STRESS_LIMITS.regimesNeeded}`,
      viz: stressColumns(regimes.map((r) => [r.label, r.value]), fmtPct),
    },
    {
      id: "spread", group: "real", status: judge(spread, withoutBest > 0),
      title: "Diversificación", question: "¿Sigue ganando sin su mejor activo?",
      main: spread ? fmtSignedMoney(withoutBest) : "—",
      rule: spread
        ? `resto mayor que 0 · corr. benchmark ${fmtNum(m.benchmark?.correlation, 2)}`
        : bySymbol.length < 2 ? "requiere 2 activos o más" : "requiere la lista completa de operaciones",
      viz: spread ? stressColumns(bySymbol.map((s) => [s.label, s.value]), fmtSignedMoney) : "",
    },
  ];
}

/* Barra con marca de umbral (reutiliza .threshold-bar) */
function stressBar(value, limit, max) {
  if (!isNum(value) || !isNum(limit)) return "";
  const pos = (v) => clamp((Number(v) / max) * 100, 0, 100).toFixed(1);
  return `<div class="threshold-bar"><span class="threshold-fill" style="width:${pos(value)}%"></span><span class="threshold-mark" style="left:${pos(limit)}%"></span></div>`;
}

/* Columnas hacia arriba (gana) o hacia abajo (pierde) desde una línea de cero */
function stressColumns(rows, fmt) {
  const ok = rows.filter(([, v]) => isNum(v));
  if (!ok.length) return "";
  const top = Math.max(...ok.map(([, v]) => Math.abs(v)), 1e-12);
  return `<div class="stress-cols">${ok
    .map(([label, v]) => {
      const h = Math.max(4, (Math.abs(v) / top) * 100).toFixed(0);
      return `<div class="stress-col" title="${escapeHtml(label)}: ${escapeHtml(fmt(v))}">
        <span class="stress-half up">${v > 0 ? `<i style="height:${h}%"></i>` : ""}</span>
        <span class="stress-half down">${v > 0 ? "" : `<i style="height:${h}%"></i>`}</span>
        <small>${escapeHtml(label)}</small></div>`;
    })
    .join("")}</div>`;
}

/* Intervalo de confianza con marca en cero */
function stressRange(low, mid, high) {
  if (![low, mid, high].every(isNum)) return "";
  const lim = Math.max(Math.abs(low), Math.abs(high), 0.5) * 1.1;
  const pos = (v) => (((Number(v) + lim) / (2 * lim)) * 100).toFixed(1);
  return `<div class="stress-range">
    <span class="stress-range-line" style="left:${pos(low)}%;right:${(100 - pos(high)).toFixed(1)}%"></span>
    <span class="stress-range-dot" style="left:${pos(mid)}%"></span><span class="stress-range-zero"></span>
    <small>${fmtNum(low, 2)} a ${fmtNum(high, 2)}</small><small class="mid">0</small></div>`;
}

/* Un cuadro por combinación: lleno = Sharpe positivo, hueco = negativo */
function stressHeat(rows) {
  if (!rows.length) return "";
  return `<div class="stress-heat" style="grid-template-columns:repeat(${rows[0].length},1fr)">${rows
    .flat()
    .map((v) => `<i class="${isNum(v) ? (v > 0 ? "pos" : "neg") : ""}" title="Sharpe ${fmtNum(v, 2)}"></i>`)
    .join("")}</div>`;
}

function stressChips(list) {
  if (!list.some((r) => isNum(r.value))) return "";
  return `<div class="stress-chips">${list
    .map((r) => `<span class="${r.ok ? "pass" : "fail"}" title="mínimo ${fmtNum(r.min, 1)}">${r.ok ? "✓" : "✕"} ${r.label} ${fmtNum(r.value, 2)}</span>`)
    .join("")}</div>`;
}

function renderStressOverview(data) {
  const root = document.getElementById("stress-root");
  const tests = buildStressTests(data);
  const known = tests.filter((t) => t.status !== "na");
  const passed = known.filter((t) => t.status === "pass").length;
  const filter = state.stressFilter || "all";
  const STATE_LABEL = { pass: "✓ SUPERADA", fail: "✕ FALLA", na: "SIN DATOS" };
  document.getElementById("subtab-stress-count").textContent = `${passed}/${known.length}`;

  const card = (t) => `
    <article class="stress-card ${t.status}" data-stress="${t.id}">
      <div class="stress-card-head"><h3>${t.title}</h3><span class="val-state ${t.status}">${STATE_LABEL[t.status]}</span></div>
      <p>${t.question}</p>
      <strong class="mono">${escapeHtml(t.main)}</strong>
      <div class="stress-viz">${t.status === "na" ? "" : t.viz}</div>
      <footer><span>${escapeHtml(t.rule)}</span>${t.official ? `<b title="Cuenta para el veredicto PASS/FAIL">Oficial</b>` : ""}</footer>
    </article>`;

  const groups = STRESS_GROUPS.map(([key, name, question]) => {
    const all = tests.filter((t) => t.group === key);
    const shown = all.filter((t) => filter === "all" || (filter === "fail" ? t.status === "fail" : t.official));
    return { key, name, question, all, shown, ok: all.filter((t) => t.status === "pass").length };
  });

  root.innerHTML = `
    <section class="panel stress-summary">
      <div class="stress-score"><strong class="mono">${passed}<span>/${known.length}</span></strong><p>pruebas superadas</p></div>
      <div class="stress-meters">${groups
        .map((g) => `<div class="stress-meter"><span>${g.name}</span><div>${g.all.map((t) => `<i class="${t.status}" title="${t.title}"></i>`).join("")}</div><b class="mono">${g.ok}/${g.all.length}</b></div>`)
        .join("")}</div>
      <div class="stress-side">
        <div class="mode-pills" role="group" aria-label="Filtrar pruebas">${[["all", "Todas"], ["fail", "Fallidas"], ["official", "Oficiales"]]
          .map(([k, label]) => `<button type="button" class="pill-btn ${filter === k ? "active" : ""}" aria-pressed="${filter === k}" data-stress-filter="${k}">${label}</button>`)
          .join("")}</div>
        <p>El veredicto PASS/FAIL depende solo de las 7 oficiales. Las demás orientan.</p>
      </div>
    </section>
    ${groups
      .filter((g) => g.shown.length)
      .map((g) => `<section class="stress-group"><header><h2 class="panel-title">${g.name}</h2><p class="panel-sub">${g.question}</p></header><div class="stress-grid">${g.shown.map(card).join("")}</div></section>`)
      .join("")}`;

  root.onclick = (e) => {
    const btn = e.target.closest("[data-stress-filter]");
    if (!btn) return;
    state.stressFilter = btn.dataset.stressFilter;
    renderStressOverview(data);
    root.querySelector(`[data-stress-filter="${state.stressFilter}"]`)?.focus();
  };
}

function renderChartGallery() {
  const gallery = document.getElementById("chart-gallery");
  const allCharts = state.selectedExpData?.charts || [];
  const charts = state.chartCategory === "all"
    ? allCharts
    : allCharts.filter((c) => c.category === state.chartCategory);

  gallery.innerHTML = charts.length
    ? charts
        .map(
          (c) => `
        <button type="button" class="chart-card" data-url="${escapeHtml(c.url)}" data-label="${escapeHtml(c.label)}">
          <img src="${escapeHtml(c.url)}" alt="${escapeHtml(c.label)}" loading="lazy" />
          <div class="chart-card-cap">
            <span>${escapeHtml(c.label)}</span>
            <span class="mono" style="font-size:11px;color:var(--ink-3)">Ampliar ↗</span>
          </div>
        </button>`
        )
        .join("")
    : `<div style="padding:18px;color:var(--ink-3)">Sin figuras en esta categoría.</div>`;

  gallery.querySelectorAll(".chart-card").forEach((btn) => {
    btn.addEventListener("click", () => openLightbox(btn.dataset.url, btn.dataset.label));
  });
}

function renderTradesTable() {
  const data = state.selectedExpData;
  const tbody = document.getElementById("trades-tbody");
  const badge = document.getElementById("tr-count-badge");
  if (!data) {
    tbody.innerHTML = "";
    badge.textContent = "0";
    return;
  }

  const q = (document.getElementById("tr-search").value || "").trim().toLowerCase();
  const side = document.getElementById("tr-side").value;
  const reason = document.getElementById("tr-reason").value;

  const filtered = (data.trades || []).filter((t) => {
    if (q && !String(t.symbol || "").toLowerCase().includes(q)) return false;
    if (side !== "all" && t.direction !== side) return false;
    if (reason !== "all" && t.exit_reason !== reason) return false;
    return true;
  });

  badge.textContent = `${filtered.length} / ${data.trades_count ?? 0}`;
  document.getElementById("trades-sub").textContent =
    `Mostrando ${filtered.length} de ${data.trades_count ?? 0} operaciones cerradas (las últimas ${(data.trades || []).length} en pantalla; usa CSV para todas).`;

  tbody.innerHTML = filtered.length
    ? filtered
        .map(
          (t) => `
        <tr>
          <td class="mono">${t.trade_id}</td>
          <td class="mono">${escapeHtml(t.symbol)}</td>
          <td><span class="badge ${t.direction === "long" ? "pass" : "neutral"}">${escapeHtml(t.direction)}</span></td>
          <td class="mono">${escapeHtml(t.entry_time)}</td>
          <td class="mono">${escapeHtml(t.exit_time)}</td>
          <td class="num">${fmtNum(t.entry_ref_price, 2)}</td>
          <td class="num">${fmtNum(t.exit_ref_price, 2)}</td>
          <td class="num ${t.net_pnl >= 0 ? "pos" : "neg"}">${fmtMoney(t.net_pnl)}</td>
          <td class="num ${t.return_pct >= 0 ? "pos" : "neg"}">${fmtPct(t.return_pct, 2)}</td>
          <td class="num">${t.bars_held}</td>
          <td class="mono">${escapeHtml(t.exit_reason)}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="11" style="text-align:center;color:var(--ink-3);padding:18px">Sin operaciones que coincidan con el filtro.</td></tr>`;
}

function renderRegistryTable() {
  const ov = state.overview;
  const regBody = document.getElementById("registry-tbody");
  const badge = document.getElementById("reg-count-badge");
  if (!ov) return;

  const q = (document.getElementById("reg-search").value || "").trim().toLowerCase();
  const verdict = document.getElementById("reg-verdict").value;
  const strat = document.getElementById("reg-strategy").value;

  const filtered = ov.runs.filter((r) => {
    if (q && !`${r.experiment_name} ${r.exp_id} ${r.strategy_name}`.toLowerCase().includes(q)) return false;
    if (verdict !== "all" && r.verdict !== verdict) return false;
    if (strat !== "all" && r.strategy_name !== strat) return false;
    return true;
  });

  badge.textContent = `${filtered.length} / ${ov.runs.length}`;
  regBody.innerHTML = filtered.length
    ? filtered
        .map(
          (r) => `
        <tr class="clickable" data-exp-id="${escapeHtml(r.exp_id)}">
          <td class="mono">#${r.trial_id}</td>
          <td style="color:var(--ink-1)">${escapeHtml(r.experiment_name)}</td>
          <td class="mono">${escapeHtml(r.strategy_name)}</td>
          <td><span class="badge neutral">${escapeHtml(r.phase)}</span></td>
          <td><span class="badge ${r.verdict === "PASS" ? "pass" : "fail"}">${escapeHtml(r.verdict)}</span></td>
          <td class="num">${fmtNum(r.sharpe, 2)}</td>
          <td class="num ${r.total_return >= 0 ? "pos" : "neg"}">${fmtPct(r.total_return, 2)}</td>
          <td class="num">${fmtPct(r.max_drawdown, 2)}</td>
          <td class="num">${r.n_trades ?? "—"}</td>
          <td class="mono">${escapeHtml(String(r.created_at_utc).slice(0, 16).replace("T", " "))}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="10" style="text-align:center;color:var(--ink-3);padding:20px">Sin registros que coincidan con el filtro.</td></tr>`;
  regBody.querySelectorAll("tr.clickable").forEach((tr) => {
    tr.addEventListener("click", () => {
      switchView("report");
      loadExperiment(tr.dataset.expId);
    });
  });
}

function openLightbox(url, label) {
  document.getElementById("lightbox-title").textContent = label;
  const img = document.getElementById("lightbox-img");
  img.src = url;
  img.alt = label;
  document.getElementById("lightbox").hidden = false;
}

function closeLightbox() {
  document.getElementById("lightbox").hidden = true;
  document.getElementById("lightbox-img").src = "";
}

/* ===== old_strategy_preview.js ===== */
function renderStrategyParams(strategyName, overrideParams = null) {
  const schema = state.overview?.strategy_schemas?.[strategyName];
  const container = document.getElementById("dynamic-strategy-params");
  const desc = document.getElementById("strategy-desc");
  if (!schema || !container) return;
  desc.textContent = schema.description || "Parámetros de la estrategia";
  container.innerHTML = (schema.params || [])
    .map((p) => {
      const step = p.type === "int" ? "1" : "0.1";
      const val = overrideParams && overrideParams[p.key] !== undefined ? overrideParams[p.key] : p.default;
      return `
        <label class="field">
          <span>${escapeHtml(p.label)}</span>
          <input class="control mono" type="number" data-param-key="${escapeHtml(p.key)}"
                 data-param-type="${escapeHtml(p.type)}" value="${val}"
                 min="${p.min ?? 0}" step="${step}" />
        </label>`;
    })
    .join("");
}

function collectStrategyParams() {
  const out = {};
  document.querySelectorAll("#dynamic-strategy-params input[data-param-key]").forEach((inp) => {
    const k = inp.dataset.paramKey;
    out[k] = inp.dataset.paramType === "int" ? parseInt(inp.value, 10) : parseFloat(inp.value);
  });
  return out;
}

function cloneCurrentExperiment() {
  const cfg = state.selectedExpData?.config;
  if (!cfg) return;
  document.getElementById("f-name").value = `${cfg.experiment_name}_v2`;
  document.getElementById("f-hypothesis").value = cfg.hypothesis || "";
  document.getElementById("f-market").value = cfg.market_profile || "cripto";
  document.getElementById("f-strategy").value = cfg.strategy_name;
  renderStrategyParams(cfg.strategy_name, cfg.strategy_params || {});
  document.getElementById("f-symbols").value = (cfg.symbols || []).join(", ");
  document.getElementById("f-benchmark").value = cfg.benchmark_symbol || "";
  document.getElementById("f-seed").value = cfg.random_seed ?? 42;
  document.getElementById("f-capital").value = cfg.initial_capital ?? 100000;
  document.getElementById("f-sizing").value = cfg.sizing_mode || "compounding";
  document.getElementById("f-riskfrac").value = cfg.risk_fraction_per_trade ?? 0.3;
  document.getElementById("f-maxpos").value = cfg.max_positions ?? 3;
  document.getElementById("f-leverage").value = cfg.max_gross_leverage ?? 1.0;
  document.getElementById("f-short").checked = Boolean(cfg.allow_short);
  document.getElementById("f-ct").value = cfg.coin_toss_simulations ?? 1000;
  document.getElementById("f-mc").value = cfg.monte_carlo_simulations ?? 1000;
  document.getElementById("f-wf").value = cfg.walk_forward_splits ?? 5;
  document.getElementById("f-purge").value = cfg.purge_bars ?? 5;
  document.getElementById("f-embargo").value = cfg.embargo_bars ?? 5;
  document.getElementById("f-holdout-frac").value = Math.round((cfg.holdout_fraction ?? 0.25) * 100);
  const c = cfg.pass_fail_criteria || {};
  document.getElementById("c-min-trades").value = c.min_trades ?? 30;
  document.getElementById("c-max-dd").value = Math.round((c.max_drawdown_limit ?? 0.35) * 100);
  document.getElementById("c-max-pbo").value = c.max_pbo ?? 0.3;
  document.getElementById("c-min-dsr").value = c.min_dsr ?? 0.95;
  document.getElementById("c-ct-pct").value = c.min_coin_toss_percentile ?? 95;
  document.getElementById("c-wf-ratio").value = c.min_wf_oos_is_ratio ?? 0.5;
  switchView("run");
  checkHoldoutStatus();
  showToast(`Parámetros clonados desde "${cfg.experiment_name}".`);
}

let holdoutTimer = null;
async function checkHoldoutStatus() {
  const pill = document.getElementById("holdout-status-pill");
  const name = document.getElementById("f-name").value.trim();
  if (!name) {
    pill.hidden = true;
    return;
  }
  try {
    const res = await apiGet(`/api/holdout-status?experiment_name=${encodeURIComponent(name)}`);
    pill.hidden = false;
    if (res.used) {
      pill.textContent = "HOLDOUT USADO";
      pill.className = "holdout-pill mono locked";
    } else {
      pill.textContent = "HOLDOUT LIBRE";
      pill.className = "holdout-pill mono ok";
    }
  } catch {
    pill.hidden = true;
  }
}

function fillPresetSelects(presets) {
  const list = presets || [];
  ["f-preset", "g-preset"].forEach((id) => {
    const sel = document.getElementById(id);
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = list
      .map((p) => `<option value="${escapeHtml(p.name)}">${escapeHtml(p.label || p.name)}</option>`)
      .join("");
    const names = list.map((p) => p.name);
    sel.value = names.includes(prev) ? prev : names.includes("regime") ? "regime" : names[0] || "";
  });
  updatePresetHints();
}

function updatePresetHints() {
  const presets = state.overview?.synthetic_presets || [];
  const descOf = (id) => {
    const val = document.getElementById(id)?.value;
    return presets.find((p) => p.name === val);
  };
  const f = descOf("f-preset");
  const g = descOf("g-preset");
  const fh = document.getElementById("preset-hint");
  if (fh && f) fh.textContent = `${f.label}: ${f.description} (aplica a demo y fallback)`;
  const gh = document.getElementById("g-preset-hint");
  if (gh && g) gh.textContent = `${g.label}: ${g.description}`;
}

function renderLocalDatasetChips() {
  const wrap = document.getElementById("f-local-chips");
  if (!wrap) return;
  const datasets = (state.overview?.datasets || []).filter((d) => d.parquet_exists !== false);
  if (!datasets.length) {
    wrap.innerHTML = `<span class="hint">Aún no hay Parquet locales. En modo local se usará el dataset sintético como respaldo.</span>`;
    return;
  }
  const current = document.getElementById("f-symbols").value.split(",").map((s) => s.trim()).filter(Boolean);
  wrap.innerHTML = datasets
    .map((d) => {
      const active = current.includes(d.symbol);
      return `<button type="button" class="chip-btn ${active ? "active" : ""}" data-chip-symbol="${escapeHtml(d.symbol)}" title="${d.row_count} barras · ${escapeHtml(d.market)}">${escapeHtml(d.symbol)} <span class="mono">· ${d.row_count}</span></button>`;
    })
    .join("");
  wrap.querySelectorAll(".chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sym = btn.dataset.chipSymbol;
      const input = document.getElementById("f-symbols");
      const syms = input.value.split(",").map((s) => s.trim()).filter(Boolean);
      if (syms.includes(sym)) {
        const next = syms.filter((s) => s !== sym);
        input.value = next.join(", ");
      } else {
        syms.push(sym);
        input.value = syms.join(", ");
        const bm = document.getElementById("f-benchmark");
        if (!bm.value.trim()) bm.value = sym;
      }
      renderLocalDatasetChips();
    });
  });
}

function setRunMode(mode) {
  document.getElementById("f-mode").value = mode;
  document.querySelectorAll(".seg-btn").forEach((x) => {
    x.classList.toggle("active", x.dataset.mode === mode);
  });
  const picker = document.getElementById("local-picker");
  if (picker) picker.hidden = mode !== "real";
  const hint = document.getElementById("symbols-hint");
  if (hint) {
    hint.textContent =
      mode === "real"
        ? "Símbolos del Parquet local. Si falta alguno y el fallback está activo, se generará un dataset sintético completo."
        : "Símbolos del dataset sintético multi-activo (el benchmark debe estar entre ellos).";
  }
  if (mode === "real") {
    renderLocalDatasetChips();
    const datasets = (state.overview?.datasets || []).filter((d) => d.parquet_exists !== false);
    if (datasets.length) {
      const syms = datasets.map((d) => d.symbol);
      document.getElementById("f-symbols").value = syms.join(", ");
      document.getElementById("f-benchmark").value = syms[0];
    }
  }
}

async function previewSynthetic() {
  const status = document.getElementById("synthetic-preview-status");
  const wrap = document.getElementById("synthetic-preview-wrap");
  const btn = document.getElementById("btn-preview-synthetic");
  const symbols = document
    .getElementById("f-symbols")
    .value.split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  if (!symbols.length) {
    showToast("Indica al menos un símbolo para previsualizar.", true);
    return;
  }
  btn.disabled = true;
  status.textContent = "Generando vista previa…";
  try {
    const res = await fetch("/api/synthetic/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbols,
        market_profile: document.getElementById("f-market").value,
        preset: document.getElementById("f-preset").value,
        n_bars: Number(document.getElementById("f-nbars").value),
        seed: Number(document.getElementById("f-seed").value),
        correlation: Number(document.getElementById("f-corr").value),
      }),
    });
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || "No se pudo generar la vista previa");
    const corr = body.avg_realized_correlation != null ? body.avg_realized_correlation.toFixed(3) : "—";
    status.textContent = `Preset ${body.preset} · ${body.n_bars} barras · ${body.periods_per_year}/año · corr media ${corr}`;
    wrap.hidden = false;
    wrap.innerHTML = `
      <table class="data-table">
        <thead><tr><th>Símbolo</th><th class="num">Barras</th><th>Rango</th><th class="num">Inicio</th><th class="num">Fin</th><th class="num">Retorno</th><th class="num">Vol anual</th><th class="num">MDD</th><th class="num">Skew</th><th class="num">Ex. Kurt</th></tr></thead>
        <tbody>
          ${body.symbols
            .map(
              (s) => `<tr>
                <td class="mono">${escapeHtml(s.symbol)}</td>
                <td class="num">${s.bars}</td>
                <td class="mono">${escapeHtml(s.start)} → ${escapeHtml(s.end)}</td>
                <td class="num">${fmtNum(s.start_price, 2)}</td>
                <td class="num">${fmtNum(s.end_price, 2)}</td>
                <td class="num ${s.total_return_pct >= 0 ? "pos" : "neg"}">${s.total_return_pct >= 0 ? "+" : ""}${fmtNum(s.total_return_pct, 2)}%</td>
                <td class="num">${fmtNum(s.volatility_annual_pct, 2)}%</td>
                <td class="num neg">${fmtNum(s.max_drawdown_pct, 2)}%</td>
                <td class="num">${fmtNum(s.skewness, 2)}</td>
                <td class="num">${fmtNum(s.kurtosis_excess, 2)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  } catch (err) {
    status.textContent = "";
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
  }
}

/* ===== old_compare.js ===== */
function renderCompareOverlayChart(expA, expB) {
  const wrap = document.getElementById("compare-chart-wrap");
  const sa = expA.equity_series || [];
  const sb = expB.equity_series || [];
  if (sa.length < 2 || sb.length < 2) {
    wrap.hidden = true;
    return;
  }
  const norm = (s) => {
    const base = s[0].equity || 1;
    return s.map((d) => ({ t: d.t, v: (d.equity / base) * 100 }));
  };
  const na = norm(sa);
  const nb = norm(sb);
  const allV = [...na.map((d) => d.v), ...nb.map((d) => d.v), 100];
  const minV = Math.min(...allV);
  const maxV = Math.max(...allV);
  const range = Math.max(maxV - minV, 1e-6);

  const W = 940;
  const H = 190;
  const PAD_L = 52;
  const PAD_R = 16;
  const PAD_T = 22;
  const PAD_B = 24;
  const plotW = W - PAD_L - PAD_R;
  const plotH = H - PAD_T - PAD_B;
  const yOf = (v) => PAD_T + plotH - ((v - minV) / range) * plotH;
  const pathOf = (arr) =>
    arr.map((d, i) => `${i === 0 ? "M" : "L"}${(PAD_L + (i / (arr.length - 1)) * plotW).toFixed(1)},${yOf(d.v).toFixed(1)}`).join(" ");

  wrap.hidden = false;
  wrap.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Curvas normalizadas A vs B">
      <line x1="${PAD_L}" y1="${yOf(100).toFixed(1)}" x2="${W - PAD_R}" y2="${yOf(100).toFixed(1)}" stroke="rgba(255,255,255,0.14)" stroke-dasharray="3,4" />
      <text x="${PAD_L - 8}" y="${PAD_T + 8}" text-anchor="end" fill="#708096" font-size="10" font-family="monospace">${maxV.toFixed(1)}</text>
      <text x="${PAD_L - 8}" y="${PAD_T + plotH}" text-anchor="end" fill="#708096" font-size="10" font-family="monospace">${minV.toFixed(1)}</text>
      <path d="${pathOf(na)}" fill="none" stroke="#4f9cf9" stroke-width="1.8" />
      <path d="${pathOf(nb)}" fill="none" stroke="#e0a64b" stroke-width="1.6" stroke-dasharray="5,3" />
      <text x="${PAD_L}" y="13" fill="#4f9cf9" font-size="11" font-family="monospace">● A: ${escapeHtml(expA.config?.experiment_name || expA.exp_id)}</text>
      <text x="${PAD_L + 290}" y="13" fill="#e0a64b" font-size="11" font-family="monospace">● B: ${escapeHtml(expB.config?.experiment_name || expB.exp_id)}</text>
      <text x="${PAD_L}" y="${H - 6}" fill="#708096" font-size="10" font-family="monospace">Base 100</text>
    </svg>`;
}

async function runCompare() {
  const a = document.getElementById("cmp-a").value;
  const b = document.getElementById("cmp-b").value;
  if (!a || !b) return;
  try {
    const [data, fullA, fullB] = await Promise.all([
      apiGet(`/api/experiments/compare?exp_a=${encodeURIComponent(a)}&exp_b=${encodeURIComponent(b)}`),
      apiGet(`/api/experiments/${encodeURIComponent(a)}`),
      apiGet(`/api/experiments/${encodeURIComponent(b)}`),
    ]);
    renderCompareOverlayChart(fullA, fullB);
    const { a: da, b: db } = data;
    const rows = [
      ["Veredicto", da.verdict, db.verdict, null],
      ["Estrategia", da.strategy, db.strategy, null],
      ["Git commit", da.git_commit, db.git_commit, null],
      ["Retorno total", fmtPct(da.total_return, 2), fmtPct(db.total_return, 2), [da.total_return, db.total_return, "max"]],
      ["CAGR", fmtPct(da.cagr, 2), fmtPct(db.cagr, 2), [da.cagr, db.cagr, "max"]],
      ["Sharpe", fmtNum(da.sharpe, 2), fmtNum(db.sharpe, 2), [da.sharpe, db.sharpe, "max"]],
      ["Sortino", fmtNum(da.sortino, 2), fmtNum(db.sortino, 2), [da.sortino, db.sortino, "max"]],
      ["PSR (P[Sharpe > 0])", fmtPct(da.psr, 1), fmtPct(db.psr, 1), [da.psr, db.psr, "max"]],
      ["Max Drawdown", fmtPct(da.max_drawdown, 2), fmtPct(db.max_drawdown, 2), [da.max_drawdown, db.max_drawdown, "max"]],
      ["Trades", da.n_trades ?? "—", db.n_trades ?? "—", null],
      ["Win Rate", fmtPct(da.win_rate, 1), fmtPct(db.win_rate, 1), [da.win_rate, db.win_rate, "max"]],
      ["Profit Factor", fmtNum(da.profit_factor, 2), fmtNum(db.profit_factor, 2), [da.profit_factor, db.profit_factor, "max"]],
      ["Coin Toss %", da.coin_toss_pct != null ? `${fmtNum(da.coin_toss_pct, 1)}%` : "—", db.coin_toss_pct != null ? `${fmtNum(db.coin_toss_pct, 1)}%` : "—", [da.coin_toss_pct, db.coin_toss_pct, "max"]],
      ["PBO", fmtPct(da.pbo, 1), fmtPct(db.pbo, 1), [da.pbo, db.pbo, "min"]],
      ["DSR", fmtNum(da.dsr, 3), fmtNum(db.dsr, 3), [da.dsr, db.dsr, "max"]],
      ["WF OOS/IS", da.wf_ratio != null ? `${fmtNum(da.wf_ratio, 2)}x` : "—", db.wf_ratio != null ? `${fmtNum(db.wf_ratio, 2)}x` : "—", [da.wf_ratio, db.wf_ratio, "max"]],
      [
        "Fricción 2x",
        da.friction_2x_survives === true ? "SOBREVIVE" : da.friction_2x_survives === false ? "CAE" : "—",
        db.friction_2x_survives === true ? "SOBREVIVE" : db.friction_2x_survives === false ? "CAE" : "—",
        da.friction_2x_survives != null && db.friction_2x_survives != null
          ? [da.friction_2x_survives ? 1 : 0, db.friction_2x_survives ? 1 : 0, "max"]
          : null,
      ],
    ];
    const box = document.getElementById("compare-result");
    box.hidden = false;
    box.innerHTML = `
      <table class="data-table">
        <thead><tr><th>Métrica</th><th class="num">A: ${escapeHtml(da.name)}</th><th class="num">B: ${escapeHtml(db.name)}</th></tr></thead>
        <tbody>
          ${rows.map(([lbl, va, vb, cmp]) => {
            let ca = "", cb = "";
            if (cmp && cmp[0] != null && cmp[1] != null && cmp[0] !== cmp[1]) {
              const aWins = cmp[2] === "max" ? cmp[0] > cmp[1] : cmp[0] < cmp[1];
              ca = aWins ? "pos" : "";
              cb = !aWins ? "pos" : "";
            }
            return `<tr><td>${escapeHtml(lbl)}</td><td class="num ${ca}">${escapeHtml(va)}</td><td class="num ${cb}">${escapeHtml(vb)}</td></tr>`;
          }).join("")}
        </tbody>
      </table>`;
  } catch (err) {
    showToast(err.message, true);
  }
}

/* ===== old_run_submit.js ===== */
async function handleRunSubmit(e) {
    e.preventDefault();
    const btn = document.getElementById("btn-submit-run");
    const status = document.getElementById("run-status");
    const progress = document.getElementById("run-progress");
    btn.disabled = true;
    status.hidden = false;
    status.className = "run-status mono";
    progress.hidden = false;
    const t0 = Date.now();
    const phases = [
      "Generando dataset sintético / cargando barras…",
      "Ejecutando backtest vectorizado…",
      "Coin toss, Monte Carlo y walk-forward…",
      "PBO, DSR, fricción y sensibilidad…",
      "GMM, diagnósticos de datos y gráficos…",
    ];
    const timer = setInterval(() => {
      const elapsed = Math.round((Date.now() - t0) / 1000);
      const phase = phases[Math.min(phases.length - 1, Math.floor(elapsed / 2))];
      status.textContent = `${phase} (${elapsed}s)`;
    }, 500);
    status.textContent = phases[0];

    const payload = {
      mode: document.getElementById("f-mode").value,
      evaluate_holdout: document.getElementById("f-eval-holdout").checked,
      experiment_name: document.getElementById("f-name").value.trim(),
      hypothesis: document.getElementById("f-hypothesis").value.trim(),
      strategy_name: document.getElementById("f-strategy").value,
      market_profile: document.getElementById("f-market").value,
      symbols: document.getElementById("f-symbols").value.split(",").map((s) => s.trim()).filter(Boolean),
      benchmark_symbol: document.getElementById("f-benchmark").value.trim(),
      synthetic_preset: document.getElementById("f-preset").value,
      synthetic_correlation: Number(document.getElementById("f-corr").value),
      auto_fallback_synthetic: document.getElementById("f-auto-fallback").checked,
      initial_capital: Number(document.getElementById("f-capital").value),
      sizing_mode: document.getElementById("f-sizing").value,
      risk_fraction_per_trade: Number(document.getElementById("f-riskfrac").value),
      max_positions: Number(document.getElementById("f-maxpos").value),
      max_gross_leverage: Number(document.getElementById("f-leverage").value),
      allow_short: document.getElementById("f-short").checked,
      holdout_fraction: Number(document.getElementById("f-holdout-frac").value) / 100.0,
      random_seed: Number(document.getElementById("f-seed").value),
      n_bars_demo: Number(document.getElementById("f-nbars").value),
      coin_toss_simulations: Number(document.getElementById("f-ct").value),
      monte_carlo_simulations: Number(document.getElementById("f-mc").value),
      walk_forward_splits: Number(document.getElementById("f-wf").value),
      purge_bars: Number(document.getElementById("f-purge").value),
      embargo_bars: Number(document.getElementById("f-embargo").value),
      strategy_params: collectStrategyParams(),
      pass_fail_criteria: {
        min_trades: Number(document.getElementById("c-min-trades").value),
        max_drawdown_limit: Number(document.getElementById("c-max-dd").value) / 100.0,
        min_coin_toss_percentile: Number(document.getElementById("c-ct-pct").value),
        max_pbo: Number(document.getElementById("c-max-pbo").value),
        min_dsr: Number(document.getElementById("c-min-dsr").value),
        min_wf_oos_is_ratio: Number(document.getElementById("c-wf-ratio").value),
        must_survive_2x_friction: true,
      },
    };

    try {
      const res = await fetch("/api/experiments/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || "Falló la ejecución");
      const srcLabel =
        body.data_source === "synthetic"
          ? "datos sintéticos"
          : body.data_source === "synthetic_fallback"
            ? "fallback sintético"
            : "datos locales";
      const secs = ((Date.now() - t0) / 1000).toFixed(1);
      status.className = `run-status mono ${body.verdict === "PASS" ? "ok" : ""}`;
      status.textContent = `Listo (${secs}s · ${srcLabel}): ${body.exp_id} → ${body.verdict}`;
      showToast(`Experimento ${body.exp_id} terminado: ${body.verdict} · ${srcLabel}`);
      await refreshOverview(body.exp_id);
      switchView("report");
      switchSubtab("summary");
    } catch (err) {
      status.className = "run-status mono error";
      status.textContent = err.message;
      showToast(err.message, true);
    } finally {
      clearInterval(timer);
      progress.hidden = true;
      btn.disabled = false;
    }
}

/* ===== part_06a_data_drawer.js ===== */
/* ============================================================
   Catálogo de datos locales
   ============================================================ */

function qualityOf(d) {
  return d && d.quality && typeof d.quality === "object" ? d.quality : null;
}

function gradeClass(grade) {
  const g = String(grade || "").toUpperCase();
  return ["A", "B", "C", "D"].includes(g) ? `grade-${g.toLowerCase()}` : "na";
}

function gradeColor(grade) {
  const g = String(grade || "").toUpperCase();
  return g === "A" ? SVG.pass : g === "B" ? SVG.signal : g === "C" ? SVG.warn : g === "D" ? SVG.fail : SVG.ink3;
}

function fmtSmallCount(v) {
  if (!isNum(v)) return "";
  return Number(v).toLocaleString("es-ES", { maximumFractionDigits: 1 });
}

function issueChipHtml(issue) {
  const sev = issue?.severity === "fail" ? "fail" : issue?.severity === "warn" ? "warn" : "info";
  const count = issue?.count !== null && issue?.count !== undefined ? ` · ${fmtSmallCount(issue.count)}` : "";
  return `<span class="issue-chip ${sev}">${escapeHtml(issue?.label || issue?.code || "Aviso")}${escapeHtml(count)}</span>`;
}

function renderDataKpis(datasets) {
  const wrap = document.getElementById("data-kpis");
  if (!wrap) return;
  const all = safeArr(datasets);
  const total = all.length;
  const synth = all.filter((d) => sourceTypeOf(d) === "synthetic").length;
  const real = total - synth;
  const totalBars = sum(all.map((d) => Number(d.row_count) || 0));
  const withQuality = all.map(qualityOf).filter(Boolean);
  const avgScore = mean(withQuality.map((q) => q.quality_score).filter(isNum).map(Number));
  const avgCov = mean(withQuality.map((q) => q.coverage_pct).filter(isNum).map(Number));
  const issuesDatasets = withQuality.filter((q) => safeArr(q.issues).length > 0).length;
  const scoreCls = avgScore === null ? "" : avgScore >= 80 ? "pos" : avgScore < 65 ? "warn" : "";
  const covCls = avgCov === null ? "" : avgCov < 95 ? "warn" : "";
  const grade = avgScore === null ? "—" : avgScore >= 85 ? "A" : avgScore >= 70 ? "B" : avgScore >= 55 ? "C" : "D";

  wrap.innerHTML = `
    <div class="data-kpi">
      <span class="data-kpi-label"><i class="signal"></i>Datasets</span>
      <span class="data-kpi-val">${fmtInt(total)}</span>
      <span class="data-kpi-sub">${fmtInt(real)} reales · ${fmtInt(synth)} sintéticos</span>
    </div>
    <div class="data-kpi">
      <span class="data-kpi-label"><i></i>Barras totales</span>
      <span class="data-kpi-val">${fmtInt(totalBars)}</span>
      <span class="data-kpi-sub">series OHLCV normalizadas UTC</span>
    </div>
    <div class="data-kpi">
      <span class="data-kpi-label"><i class="pass"></i>Calidad media</span>
      <span class="data-kpi-val ${scoreCls}">${avgScore === null ? "—" : `${fmtNum(avgScore, 1)}<span style="font-size:12px;color:var(--ink-3);font-weight:500"> /100</span>`}</span>
      <span class="data-kpi-sub">Grado global ${grade} · ${withQuality.length} evaluados</span>
    </div>
    <div class="data-kpi">
      <span class="data-kpi-label"><i class="warn"></i>Cobertura media</span>
      <span class="data-kpi-val ${covCls}">${avgCov === null ? "—" : `${fmtNum(avgCov, 1)}%`}</span>
      <span class="data-kpi-sub">${fmtInt(issuesDatasets)} datasets con avisos</span>
    </div>
    <div class="data-kpi">
      <span class="data-kpi-label"><i class="synth"></i>Sintéticos</span>
      <span class="data-kpi-val ${synth ? "synth" : ""}">${fmtInt(synth)}</span>
      <span class="data-kpi-sub">${synth ? "deterministas · sellados SHA-256" : "sin series sintéticas aún"}</span>
    </div>`;
}

function datasetCardHtml(d) {
  const src = sourceTypeOf(d);
  const q = qualityOf(d);
  const grade = q?.quality_grade || "—";
  const score = q?.quality_score;
  const issues = safeArr(q?.issues);
  const ret = isNum(d.total_return_pct) ? Number(d.total_return_pct) : null;
  const sparkColor = src === "synthetic" ? SVG.synth : src === "yahoo" ? SVG.warn : ret !== null && ret < 0 ? SVG.fail : SVG.signal;
  let issuesHtml;
  if (d.parquet_exists === false) {
    issuesHtml = `<span class="issue-chip fail">Parquet ausente</span>`;
  } else if (issues.length) {
    issuesHtml = issues.slice(0, 2).map(issueChipHtml).join("");
    if (issues.length > 2) issuesHtml += `<span class="issue-chip info">+${issues.length - 2}</span>`;
  } else if (q) {
    issuesHtml = `<span class="ds-clean">Sin incidencias detectadas</span>`;
  } else {
    issuesHtml = `<span class="issue-chip info">Sin evaluación de calidad</span>`;
  }
  const disabledAttr = d.parquet_exists === false ? ' disabled title="El Parquet procesado no existe"' : "";
  return `<article class="ds-card" tabindex="0" data-symbol="${escapeHtml(d.symbol)}" aria-label="Abrir ficha de ${escapeHtml(d.symbol)}">
    <div class="ds-card-top">
      <div class="ds-identity">
        <span class="ds-symbol">${escapeHtml(d.symbol)}</span>
        <span class="ds-market-tag">${escapeHtml(d.market || "—")}</span>
        <span class="ds-source-badge ${src}">${escapeHtml(SOURCE_LABELS[src] || "Local")}</span>
      </div>
      <span class="ds-quality ${gradeClass(grade)}" title="Calidad ${score !== null && score !== undefined ? `${fmtNum(score, 1)}/100` : "no disponible"}">${score !== null && score !== undefined ? fmtNum(score, 0) : "—"}<small>${escapeHtml(grade)}</small></span>
    </div>
    <div class="ds-sparkline">${sparklineSvg(d.sparkline, { color: sparkColor, width: 240, height: 64 })}</div>
    <div class="ds-metrics">
      <div class="ds-metric"><span>Retorno</span><strong class="${ret === null ? "" : ret >= 0 ? "pos" : "neg"}">${ret === null ? "—" : `${ret >= 0 ? "+" : ""}${fmtNum(ret, 2)}%`}</strong></div>
      <div class="ds-metric"><span>Barras</span><strong>${fmtInt(d.row_count)}</strong></div>
      <div class="ds-metric"><span>Cobertura</span><strong>${isNum(q?.coverage_pct) ? `${fmtNum(q.coverage_pct, 1)}%` : "—"}</strong></div>
    </div>
    <div class="ds-coverage-row">
      ${coverageStripHtml(d.coverage_strip) || `<div class="ds-coverage"></div>`}
      <span class="mono">${escapeHtml(fmtShortDate(d.start_utc))} → ${escapeHtml(fmtShortDate(d.end_utc))}</span>
    </div>
    <div class="ds-card-meta mono">${escapeHtml(d.source_file || "—")} · ${fmtNum(d.size_kb, 1)} KB · ${escapeHtml(String(d.sha256 || "").slice(0, 10))}…</div>
    <div class="ds-issues">${issuesHtml}</div>
    <div class="ds-card-actions">
      <button type="button" class="btn btn-ghost btn-xs ds-use" data-ds-action="use" data-symbol="${escapeHtml(d.symbol)}"${disabledAttr}>Usar en backtest</button>
      <button type="button" class="btn btn-ghost btn-xs ds-view" data-ds-action="view" data-symbol="${escapeHtml(d.symbol)}">Ficha</button>
      <button type="button" class="btn btn-ghost btn-xs ds-delete" data-ds-action="delete" data-symbol="${escapeHtml(d.symbol)}">Borrar</button>
    </div>
  </article>`;
}

function filteredDatasets() {
  const all = safeArr(state.overview?.datasets);
  const f = state.dsFilters;
  const q = (f.search || "").trim().toLowerCase();
  let list = all.filter((d) => {
    const src = sourceTypeOf(d);
    if (f.type === "local" && src === "synthetic") return false;
    if (f.type === "synthetic" && src !== "synthetic") return false;
    if (f.type === "issues" && !safeArr(qualityOf(d)?.issues).length) return false;
    if (f.market !== "all" && d.market !== f.market) return false;
    if (q) {
      const hay = `${d.symbol} ${d.market || ""} ${d.source_file || ""} ${SOURCE_LABELS[src] || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  const numOr = (v, fallback = -Infinity) => (isNum(v) ? Number(v) : fallback);
  const sorters = {
    symbol: (a, b) => String(a.symbol).localeCompare(String(b.symbol), "es", { numeric: true }),
    quality: (a, b) => numOr(qualityOf(b)?.quality_score, -1) - numOr(qualityOf(a)?.quality_score, -1),
    bars: (a, b) => numOr(b.row_count, 0) - numOr(a.row_count, 0),
    recent: (a, b) => String(b.end_utc || "").localeCompare(String(a.end_utc || "")),
    return: (a, b) => numOr(b.total_return_pct, -1e12) - numOr(a.total_return_pct, -1e12),
  };
  list = list.slice().sort(sorters[f.sort] || sorters.symbol);
  return list;
}

function renderDataView() {
  const all = safeArr(state.overview?.datasets);
  renderDataKpis(all);

  const setText = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  };
  const synthCount = all.filter((d) => sourceTypeOf(d) === "synthetic").length;
  const localCount = all.length - synthCount;
  const issuesCount = all.filter((d) => safeArr(qualityOf(d)?.issues).length > 0).length;
  setText("ds-count-all", String(all.length));
  setText("ds-count-local", String(localCount));
  setText("ds-count-synthetic", String(synthCount));
  setText("ds-count-issues", String(issuesCount));

  document.querySelectorAll("#ds-type-pills [data-ds-type]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.dsType === state.dsFilters.type);
  });

  const mf = document.getElementById("ds-market-filter");
  if (mf) {
    const markets = Array.from(new Set(all.map((d) => d.market).filter(Boolean))).sort();
    if (!markets.includes(state.dsFilters.market)) state.dsFilters.market = "all";
    mf.innerHTML =
      `<option value="all">Mercado: Todos</option>` +
      markets.map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`).join("");
    mf.value = state.dsFilters.market;
  }
  const sortSel = document.getElementById("ds-sort");
  if (sortSel) sortSel.value = state.dsFilters.sort;

  const list = filteredDatasets();
  setText("ds-count-badge", `${list.length} / ${all.length}`);
  const grid = document.getElementById("datasets-grid");
  const empty = document.getElementById("datasets-empty");
  const noResults = document.getElementById("datasets-no-results");
  if (grid) {
    grid.innerHTML = all.length && list.length ? list.map(datasetCardHtml).join("") : "";
    grid.hidden = !list.length;
  }
  if (empty) empty.hidden = all.length > 0;
  if (noResults) noResults.hidden = !(all.length > 0 && list.length === 0);
}

function resetDsFilters() {
  state.dsFilters = { search: "", type: "all", market: "all", sort: "symbol" };
  const search = document.getElementById("ds-search");
  if (search) search.value = "";
  const sortSel = document.getElementById("ds-sort");
  if (sortSel) sortSel.value = "symbol";
  renderDataView();
}

/* ============================================================
   Drawer: ficha completa del dataset
   ============================================================ */

let _drawerSeq = 0;

function closeDrawer() {
  _drawerSeq += 1;
  const layer = document.getElementById("dataset-drawer");
  if (layer) layer.hidden = true;
  state.drawer = { symbol: null, data: null, tab: "summary", loading: false, error: "" };
}

function priceSeriesSvg(series, src) {
  const pts = safeArr(series)
    .filter((p) => isNum(p.close))
    .map((p) => ({ t: String(p.t || ""), c: Number(p.close) }));
  if (pts.length < 2) {
    return `<div class="drawer-empty">Sin serie de precios disponible para dibujar.</div>`;
  }
  const W = 580;
  const H = 168;
  const PAD_L = 54;
  const PAD_R = 12;
  const PAD_T = 14;
  const PAD_B = 24;
  const plotW = W - PAD_L - PAD_R;
  const plotH = H - PAD_T - PAD_B;
  const vals = pts.map((p) => p.c);
  let mn = Math.min(...vals);
  let mx = Math.max(...vals);
  if (mx - mn < 1e-12) { mn -= 1; mx += 1; }
  const pad = (mx - mn) * 0.06;
  mn -= pad;
  mx += pad;
  const xOf = (i) => PAD_L + (i / (pts.length - 1)) * plotW;
  const yOf = (v) => PAD_T + (1 - (v - mn) / (mx - mn)) * plotH;
  const line = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(2)},${yOf(p.c).toFixed(2)}`).join(" ");
  const area = `${line} L${xOf(pts.length - 1).toFixed(2)},${(PAD_T + plotH).toFixed(2)} L${xOf(0).toFixed(2)},${(PAD_T + plotH).toFixed(2)} Z`;
  const col = src === "synthetic" ? SVG.synth : src === "yahoo" ? SVG.warn : SVG.signal;
  const gid = `drawer-price-${++_svgUid}`;
  const fmtPrice = (v) => (v >= 1000 ? fmtInt(v) : fmtNum(v, v >= 10 ? 2 : 4));
  const ticks = [0, 0.5, 1].map((r) => mn + (mx - mn) * r);
  let svg = `<defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${col}" stop-opacity="0.22"/><stop offset="100%" stop-color="${col}" stop-opacity="0"/></linearGradient></defs>`;
  ticks.forEach((t) => {
    const y = yOf(t);
    svg += `<line x1="${PAD_L}" y1="${y.toFixed(1)}" x2="${W - PAD_R}" y2="${y.toFixed(1)}" stroke="${SVG.soft}" stroke-dasharray="2,4"/>`;
    svg += svgText(PAD_L - 6, y + 3, fmtPrice(t), { anchor: "end", fill: SVG.ink3, size: 8.6, cls: "t-num" });
  });
  svg += `<path d="${area}" fill="url(#${gid})"/>`;
  svg += `<path d="${line}" fill="none" stroke="${col}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>`;
  svg += `<circle cx="${xOf(pts.length - 1).toFixed(2)}" cy="${yOf(pts[pts.length - 1].c).toFixed(2)}" r="3" fill="${col}" stroke="#080b0f" stroke-width="1.4"/>`;
  svg += svgText(PAD_L, H - 6, fmtShortDate(pts[0].t), { fill: SVG.ink3, size: 8.6, cls: "t-num" });
  svg += svgText(W - PAD_R, H - 6, fmtShortDate(pts[pts.length - 1].t), { anchor: "end", fill: SVG.ink3, size: 8.6, cls: "t-num" });
  svg += svgText(W / 2, H - 6, `${pts.length} puntos muestreados`, { anchor: "middle", fill: SVG.ink4, size: 8.2 });
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Serie de precios de cierre">${svg}</svg>`;
}

function qualityGaugeSvg(score, grade) {
  const val = isNum(score) ? clamp(Number(score), 0, 100) : 0;
  const col = gradeColor(grade);
  const r = 42;
  const c = 2 * Math.PI * r;
  const dash = (val / 100) * c;
  return `<svg viewBox="0 0 118 118" role="img" aria-label="Calidad ${fmtNum(val, 0)} sobre 100, grado ${escapeHtml(grade || "—")}">
    <circle cx="59" cy="59" r="${r}" fill="none" stroke="rgba(255,255,255,0.07)" stroke-width="9"/>
    <circle cx="59" cy="59" r="${r}" fill="none" stroke="${col}" stroke-width="9" stroke-linecap="round" stroke-dasharray="${dash.toFixed(2)} ${c.toFixed(2)}" transform="rotate(-90 59 59)"/>
    <text x="59" y="60" text-anchor="middle" fill="${SVG.ink1}" font-size="23" font-weight="600" font-family="'Geist Mono', Consolas, monospace">${escapeHtml(fmtNum(val, 0))}</text>
    <text x="59" y="76" text-anchor="middle" fill="${SVG.ink3}" font-size="8.5" font-family="'Instrument Sans', sans-serif">/ 100</text>
  </svg>`;
}

function formatCell(v) {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return "—";
    return Number.isInteger(v) ? fmtInt(v) : Number(v).toLocaleString("es-ES", { maximumFractionDigits: 4 });
  }
  if (typeof v === "boolean") return v ? "Sí" : "No";
  return String(v);
}

function formatSampleCell(v) {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return "—";
    return Number(v).toLocaleString("es-ES", { maximumFractionDigits: 6 });
  }
  return String(v);
}

function recordsTableHtml(rows, title) {
  const list = safeArr(rows);
  if (!list.length) return `<div class="drawer-empty">Sin filas de muestra.</div>`;
  const cols = Object.keys(list[0]);
  const head = cols.map((c) => `<th class="${c !== "timestamp" ? "num" : ""}">${escapeHtml(c)}</th>`).join("");
  const body = list
    .map((r) => {
      const tds = cols.map((c) => {
        const v = r[c];
        const numeric = typeof v === "number";
        return `<td class="${c === "timestamp" ? "mono" : numeric ? "num" : ""}">${escapeHtml(c === "timestamp" ? v : formatSampleCell(v))}</td>`;
      });
      return `<tr>${tds.join("")}</tr>`;
    })
    .join("");
  return `<div class="sample-block">
    <div class="sample-title"><span class="mono">${escapeHtml(title)}</span><span>· ${list.length} filas</span></div>
    <div class="table-wrap"><table class="data-table compact"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>
  </div>`;
}

function drawerTabContentHtml(d, tab) {
  const q = qualityOf(d);
  const meta = d.metadata || {};
  if (tab === "quality") {
    if (!q) return `<div class="drawer-empty">Sin evaluación de calidad disponible para este dataset.</div>`;
    const grade = q.quality_grade || "—";
    const score = q.quality_score;
    const gCls = String(grade).toUpperCase() === "A" ? "pass" : String(grade).toUpperCase() === "D" ? "fail" : "warn";
    const issues = safeArr(q.issues);
    const issueHtml = issues.length
      ? `<div class="issue-list">${issues
          .map((it) => {
            const sev = it.severity === "warn" || it.severity === "fail" ? it.severity : "info";
            return `<div class="issue-row"><span class="issue-dot ${sev}"></span><span>${escapeHtml(it.label || it.code || "Aviso")}</span><span class="issue-count">${escapeHtml(fmtSmallCount(it.count))}</span></div>`;
          })
          .join("")}</div>`
      : `<div class="drawer-empty">Sin incidencias de calidad detectadas.</div>`;
    return `<div class="drawer-section">
      <div class="quality-hero">
        <div class="quality-gauge">${qualityGaugeSvg(score, grade)}</div>
        <div class="quality-hero-text">
          <span class="eyebrow mono" style="margin:0">SALUD DEL DATASET</span>
          <span class="quality-hero-grade ${gCls}">Grado ${escapeHtml(grade)} · ${isNum(score) ? fmtNum(score, 1) : "—"}/100</span>
          <span class="hint">Puntuación compuesta por cobertura temporal, integridad de barras, duplicados, outliers y volumen.</span>
        </div>
      </div>
      <div class="drawer-section-title">Incidencias detectadas (${issues.length})</div>
      ${issueHtml}
    </div>
    <div class="drawer-section">
      <div class="drawer-section-title">Métricas de calidad</div>
      <div class="info-grid">
        ${drawerInfoCell("Cobertura", isNum(q.coverage_pct) ? `${fmtNum(q.coverage_pct, 1)}%` : "—")}
        ${drawerInfoCell("Barras esperadas", fmtInt(q.expected_bars))}
        ${drawerInfoCell("Span temporal", isNum(q.span_days) ? `${fmtNum(q.span_days, 1)} días` : "—")}
        ${drawerInfoCell("Barras sin volumen", fmtInt(q.zero_volume_bars))}
        ${drawerInfoCell("Duplicados eliminados", fmtInt(meta.duplicates_removed))}
        ${drawerInfoCell("Huecos detectados", fmtInt(meta.missing_gaps_detected))}
        ${drawerInfoCell("Outliers marcados", fmtInt(meta.outliers_flagged))}
        ${drawerInfoCell("Tamaño Parquet", `${fmtNum(d.size_kb, 1)} KB`)}
      </div>
    </div>`;
  }
  if (tab === "schema") {
    const rows = safeArr(d.schema);
    if (!rows.length) return `<div class="drawer-empty">Sin esquema disponible.</div>`;
    return `<div class="drawer-section">
      <div class="drawer-section-title">Esquema del Parquet procesado (${rows.length} columnas)</div>
      <div class="table-wrap"><table class="data-table compact">
        <thead><tr><th>Columna</th><th>Tipo</th><th class="num">Nulos %</th><th class="num">Mín</th><th class="num">Máx</th><th class="num">Muestra</th></tr></thead>
        <tbody>${rows
          .map(
            (r) => `<tr>
              <td class="mono" style="color:var(--ink-1)">${escapeHtml(r.name)}</td>
              <td><span class="schema-dtype">${escapeHtml(r.dtype)}</span></td>
              <td class="num">${isNum(r.null_pct) ? `${fmtNum(r.null_pct, 2)}%` : "—"}</td>
              <td class="num">${escapeHtml(formatCell(r.min))}</td>
              <td class="num">${escapeHtml(formatCell(r.max))}</td>
              <td class="num">${escapeHtml(formatCell(r.sample))}</td>
            </tr>`
          )
          .join("")}</tbody>
      </table></div>
    </div>`;
  }
  if (tab === "meta") {
    if (!meta || !Object.keys(meta).length) return `<div class="drawer-empty">Sin metadata persistida para este dataset.</div>`;
    const yesNo = (v) => (v === true ? "Sí" : v === false ? "No" : "—");
    return `<div class="drawer-section">
      <div class="drawer-section-title">Trazabilidad y linaje</div>
      <div class="info-grid">
        ${drawerInfoCell("Archivo origen", meta.source_file || "—", true)}
        ${drawerInfoCell("Mercado", meta.market || "—")}
        ${drawerInfoCell("Frecuencia", meta.frequency || "—")}
        ${drawerInfoCell("Periodos / año", fmtInt(meta.periods_per_year))}
        ${drawerInfoCell("Zona original", meta.original_timezone || "—")}
        ${drawerInfoCell("Tipo de precio", meta.price_type || "—")}
        ${drawerInfoCell("Moneda", meta.currency || "—")}
        ${drawerInfoCell("Ajuste splits/div.", yesNo(meta.splits_dividends_adjusted))}
        ${drawerInfoCell("Incluye deslistados", yesNo(meta.includes_delisted))}
        ${drawerInfoCell("Filas procesadas", fmtInt(meta.row_count))}
        ${drawerInfoCell("Inicio UTC", meta.start_utc || "—")}
        ${drawerInfoCell("Fin UTC", meta.end_utc || "—")}
        ${drawerInfoCell("Duplicados / huecos / outliers", `${fmtInt(meta.duplicates_removed)} / ${fmtInt(meta.missing_gaps_detected)} / ${fmtInt(meta.outliers_flagged)}`, true)}
        ${drawerInfoCell("Ingestado UTC", meta.ingested_at_utc || "—", true)}
      </div>
    </div>
    <div class="drawer-section">
      <div class="drawer-section-title">Sello de integridad SHA-256 del Parquet</div>
      <div class="sha-box">
        <code>${escapeHtml(meta.sha256 || "—")}</code>
        ${meta.sha256 ? `<button type="button" class="btn btn-ghost btn-xs" data-copy-sha="${escapeHtml(meta.sha256)}">Copiar</button>` : ""}
      </div>
    </div>`;
  }
  if (tab === "samples") {
    return `<div class="drawer-section">
        <div class="drawer-section-title">Muestras del dataset limpio</div>
        ${recordsTableHtml(d.head, "Primeras filas (UTC)")}
        ${recordsTableHtml(d.tail, "Últimas filas (UTC)")}
      </div>`;
  }
  // summary
  const sum = d.summary || {};
  const gaps = safeArr(d.gaps);
  const gapsTotal = d.gaps_total ?? gaps.length;
  const gapsHtml = gaps.length
    ? `<div class="table-wrap"><table class="data-table compact">
        <thead><tr><th>Inicio</th><th>Fin</th><th class="num">Faltan</th><th>Tipo</th></tr></thead>
        <tbody>${gaps
          .slice(0, 12)
          .map(
            (g) => `<tr><td class="mono">${escapeHtml(g.start)}</td><td class="mono">${escapeHtml(g.end)}</td><td class="num">${fmtInt(g.missing_bars)}</td><td>${escapeHtml(g.kind || "hueco")}</td></tr>`
          )
          .join("")}</tbody>
      </table></div>`
    : `<div class="drawer-empty">Sin huecos significativos detectados.</div>`;
  return `<div class="drawer-section">
      <div class="drawer-section-title">Cobertura y estructura temporal</div>
      <div class="info-grid">
        ${drawerInfoCell("Cobertura", isNum(q?.coverage_pct) ? `${fmtNum(q.coverage_pct, 1)}%` : "—")}
        ${drawerInfoCell("Barras esperadas", fmtInt(q?.expected_bars))}
        ${drawerInfoCell("Span temporal", isNum(q?.span_days) ? `${fmtNum(q.span_days, 1)} días` : "—")}
        ${drawerInfoCell("Huecos detectados", fmtInt(gapsTotal))}
        ${drawerInfoCell("Primer cierre", formatCell(sum.first_close))}
        ${drawerInfoCell("Último cierre", formatCell(sum.last_close))}
      </div>
    </div>
    <div class="drawer-section">
      <div class="drawer-section-title">Huecos temporales (${gapsTotal}${gaps.length < gapsTotal ? `, mostrando ${gaps.length}` : ""})</div>
      ${gapsHtml}
    </div>`;
}

function drawerInfoCell(label, value, span2 = false) {
  return `<div class="info-cell${span2 ? " span-2" : ""}"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`;
}

function renderDrawer() {
  const layer = document.getElementById("dataset-drawer");
  const titleEl = document.getElementById("drawer-title");
  const badgeEl = document.getElementById("drawer-source-badge");
  const subEl = document.getElementById("drawer-subtitle");
  const bodyEl = document.getElementById("drawer-body");
  if (!layer || !bodyEl) return;
  const d = state.drawer.data;
  const sym = state.drawer.symbol || "—";
  if (!d) {
    titleEl.textContent = sym;
    badgeEl.textContent = state.drawer.loading ? "Cargando" : "Error";
    badgeEl.className = "ds-source-badge local";
    subEl.textContent = state.drawer.loading ? "Leyendo Parquet y metadata…" : state.drawer.error || "No se pudo cargar la ficha.";
    bodyEl.innerHTML = state.drawer.loading
      ? `<div class="drawer-empty">Cargando ficha del dataset…</div>`
      : `<div class="drawer-empty">${escapeHtml(state.drawer.error || "Dataset no disponible.")}</div>`;
    return;
  }
  const src = sourceTypeOf(d);
  const meta = d.metadata || {};
  const q = qualityOf(d);
  const sum = d.summary || {};
  titleEl.textContent = d.symbol || sym;
  badgeEl.textContent = SOURCE_LABELS[src] || "Local";
  badgeEl.className = `ds-source-badge ${src}`;
  subEl.textContent = `${meta.market || "—"} · ${fmtInt(d.row_count)} barras · ${fmtNum(d.size_kb, 1)} KB · ${meta.frequency || "—"}`;
  const ret = isNum(sum.return_pct) ? Number(sum.return_pct) : null;
  const statsHtml = `<div class="drawer-stats">
    <div class="drawer-stat"><span>Retorno total</span><strong class="${ret === null ? "" : ret >= 0 ? "pos" : "neg"}">${ret === null ? "—" : `${ret >= 0 ? "+" : ""}${fmtNum(ret, 2)}%`}</strong></div>
    <div class="drawer-stat"><span>Vol anual</span><strong>${isNum(sum.volatility_annual_pct) ? `${fmtNum(sum.volatility_annual_pct, 2)}%` : "—"}</strong></div>
    <div class="drawer-stat"><span>Max drawdown</span><strong class="neg">${isNum(sum.max_drawdown_pct) ? `${fmtNum(sum.max_drawdown_pct, 2)}%` : "—"}</strong></div>
    <div class="drawer-stat"><span>Cobertura</span><strong>${isNum(q?.coverage_pct) ? `${fmtNum(q.coverage_pct, 1)}%` : "—"}</strong></div>
  </div>`;
  const tabs = [
    ["summary", "Resumen"],
    ["quality", "Calidad"],
    ["schema", "Esquema"],
    ["meta", "Metadatos"],
    ["samples", "Muestras"],
  ];
  const tab = tabs.some(([id]) => id === state.drawer.tab) ? state.drawer.tab : "summary";
  bodyEl.innerHTML = `
    <div class="drawer-chart">${priceSeriesSvg(d.series, src)}</div>
    ${statsHtml}
    <div class="drawer-actions">
      <button type="button" class="btn btn-primary" data-drawer-action="use"${d.parquet_exists === false ? " disabled" : ""}>Usar en backtest</button>
      <span class="spacer"></span>
      <button type="button" class="btn btn-ghost" style="color:var(--fail)" data-drawer-action="delete">Borrar dataset</button>
    </div>
    <div class="drawer-tabs" role="tablist" aria-label="Ficha del dataset">
      ${tabs.map(([id, label]) => `<button type="button" role="tab" aria-selected="${id === tab ? "true" : "false"}" class="drawer-tab${id === tab ? " active" : ""}" data-drawer-tab="${id}">${label}</button>`).join("")}
    </div>
    <div class="drawer-section">${drawerTabContentHtml(d, tab)}</div>`;
}

async function openDatasetDrawer(symbol, opts = {}) {
  const layer = document.getElementById("dataset-drawer");
  if (!layer || !symbol) return;
  const seq = ++_drawerSeq;
  const same = state.drawer.symbol === symbol && Boolean(state.drawer.data);
  const keepTab = opts.preserveTab && same ? state.drawer.tab : "summary";
  layer.hidden = false;
  if (!opts.silent) {
    state.drawer = {
      symbol,
      data: same && opts.preserveTab ? state.drawer.data : null,
      tab: keepTab,
      loading: true,
      error: "",
    };
    renderDrawer();
  } else {
    state.drawer.loading = true;
  }
  try {
    const data = await apiGet(`/api/data/${encodeURIComponent(symbol)}/detail`);
    if (seq !== _drawerSeq) return;
    state.drawer = { symbol, data, tab: keepTab, loading: false, error: "" };
    renderDrawer();
  } catch (err) {
    if (seq !== _drawerSeq) return;
    if (opts.silent) {
      state.drawer.loading = false;
      return;
    }
    state.drawer = {
      symbol,
      data: null,
      tab: keepTab,
      loading: false,
      error: err.message || "No se pudo cargar la ficha",
    };
    renderDrawer();
    showToast(state.drawer.error, true);
  }
}

async function copyToClipboard(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fallback abajo
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    ta.remove();
    return ok;
  } catch {
    return false;
  }
}

function askConfirm(opts = {}) {
  const modal = document.getElementById("confirm-modal");
  if (!modal) return Promise.resolve(false);
  return new Promise((resolve) => {
    if (state.confirmResolver) {
      const prev = state.confirmResolver;
      state.confirmResolver = null;
      prev(false);
    }
    state.confirmResolver = resolve;
    document.getElementById("confirm-eyebrow").textContent = opts.eyebrow || "CONFIRMACIÓN";
    document.getElementById("confirm-title").textContent = opts.title || "¿Confirmar acción?";
    document.getElementById("confirm-message").textContent = opts.message || "";
    const det = document.getElementById("confirm-details");
    if (opts.details) {
      det.textContent = opts.details;
      det.hidden = false;
    } else {
      det.textContent = "";
      det.hidden = true;
    }
    const okBtn = document.getElementById("confirm-ok");
    const cancelBtn = document.getElementById("confirm-cancel");
    okBtn.textContent = opts.confirmLabel || "Confirmar";
    okBtn.className = `btn ${opts.danger ? "btn-danger" : "btn-primary"}`;
    cancelBtn.textContent = opts.cancelLabel || "Cancelar";
    modal.hidden = false;
    setTimeout(() => {
      try { cancelBtn.focus(); } catch { /* noop */ }
    }, 0);
  });
}

function resolveConfirm(value) {
  const modal = document.getElementById("confirm-modal");
  if (modal) modal.hidden = true;
  const resolver = state.confirmResolver;
  state.confirmResolver = null;
  if (resolver) resolver(Boolean(value));
}

async function deleteDataset(symbol) {
  const ds = safeArr(state.overview?.datasets).find((d) => d.symbol === symbol);
  const detail = ds
    ? `${ds.market || "—"} · ${fmtInt(ds.row_count)} barras · ${fmtNum(ds.size_kb, 1)} KB\nSHA ${String(ds.sha256 || "").slice(0, 24)}…`
    : "Se eliminarán el Parquet procesado y su metadata.";
  const ok = await askConfirm({
    eyebrow: "ELIMINAR DATASET",
    title: `¿Borrar ${symbol}?`,
    message:
      "Se eliminarán el Parquet procesado y su metadata SHA-256 del catálogo local. El archivo original en datos/crudo no se toca.",
    details: detail,
    confirmLabel: "Borrar dataset",
    cancelLabel: "Cancelar",
    danger: true,
  });
  if (!ok) return;
  try {
    const res = await fetch(`/api/data/${encodeURIComponent(symbol)}`, { method: "DELETE" });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || "No se pudo eliminar el dataset");
    showToast(`Dataset ${symbol} eliminado.`);
    if (state.drawer.symbol === symbol) closeDrawer();
    await refreshOverview();
  } catch (err) {
    showToast(err.message, true);
  }
}

function useDatasetInBacktest(symbol) {
  const ds = safeArr(state.overview?.datasets).find((d) => d.symbol === symbol);
  if (!ds) {
    showToast(`El dataset ${symbol} ya no está en el catálogo.`, true);
    return;
  }
  if (ds.parquet_exists === false) {
    showToast(`El Parquet de ${symbol} no existe en disco.`, true);
    return;
  }
  closeDrawer();
  closeUploadModal();
  closeSyntheticModal();
  setRunMode("real");
  document.getElementById("f-symbols").value = symbol;
  document.getElementById("f-benchmark").value = symbol;
  const marketSel = document.getElementById("f-market");
  if (marketSel && ds.market && Array.from(marketSel.options).some((o) => o.value === ds.market)) {
    marketSel.value = ds.market;
  }
  const nameInput = document.getElementById("f-name");
  if (nameInput && (!nameInput.value.trim() || nameInput.value.trim() === "demo_cruce_medias")) {
    nameInput.value = `${symbol.toLowerCase()}_backtest`;
  }
  renderLocalDatasetChips();
  checkHoldoutStatus();
  switchView("run");
  window.scrollTo({ top: 0, behavior: "smooth" });
  showToast(`Dataset ${symbol} cargado en Ejecutar (modo datos locales).`);
}

/* ===== part_06b_wizard.js ===== */
/* ============================================================
   Asistente de carga de archivos (wizard de 5 pasos)
   ============================================================ */

const WIZ_ACCEPT = [".csv", ".xlsx", ".xls", ".parquet"];

function existingDatasetSymbols() {
  return new Set(safeArr(state.overview?.datasets).map((d) => String(d.symbol || "").toUpperCase()));
}

function marketOptionsHtml(selected) {
  const mks = safeArr(state.overview?.markets);
  const names = mks.map((m) => m.name);
  const list = names.includes(selected) || !selected ? mks : [{ name: selected, periods_per_year: "" }, ...mks];
  return list
    .map(
      (m) =>
        `<option value="${escapeHtml(m.name)}"${m.name === selected ? " selected" : ""}>${escapeHtml(m.name)}${m.periods_per_year ? ` (${m.periods_per_year}/año)` : ""}</option>`
    )
    .join("");
}

function openUploadModal() {
  state.wizard = freshWizardState();
  const fm = document.getElementById("f-market")?.value;
  if (fm) state.wizard.market = fm;
  const modal = document.getElementById("upload-modal");
  if (!modal) return;
  state.wizard.timezone = "UTC";
  modal.hidden = false;
  renderWizard();
}

function closeUploadModal() {
  const modal = document.getElementById("upload-modal");
  if (modal) modal.hidden = true;
  state.wizard.inspectLoading = false;
  state.wizard.ingestLoading = false;
}

function setWizardFile(file) {
  const w = state.wizard;
  if (!file) return;
  const ext = (file.name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
  if (!WIZ_ACCEPT.includes(ext)) {
    w.file = null;
    w.inspectError = `Formato no soportado (${ext || "sin extensión"}). Usa CSV, XLSX o Parquet.`;
    renderWizard();
    return;
  }
  if (file.size === 0) {
    w.file = null;
    w.inspectError = "El archivo está vacío.";
    renderWizard();
    return;
  }
  if (file.size > 60 * 1024 * 1024) {
    w.file = null;
    w.inspectError = "El archivo supera el límite de 60 MB.";
    renderWizard();
    return;
  }
  w.file = file;
  w.inspectError = "";
  if (!w.symbol) {
    w.symbol =
      file.name
        .replace(/\.[^.]+$/, "")
        .toUpperCase()
        .replace(/[^A-Z0-9_.-]+/g, "_")
        .slice(0, 40) || "DATASET";
  }
  renderWizard();
}

function wizardFormData(withMap, extra = {}) {
  const w = state.wizard;
  const fd = new FormData();
  if (w.file) fd.append("file", w.file, w.file.name);
  fd.append("market", w.market || "cripto");
  fd.append("source_timezone", (w.timezone || "UTC").trim() || "UTC");
  if (withMap) {
    const map = {};
    Object.entries(w.mapping || {}).forEach(([canonical, source]) => {
      if (source) map[source] = canonical;
    });
    if (Object.keys(map).length) fd.append("column_map_json", JSON.stringify(map));
  }
  Object.entries(extra).forEach(([k, v]) => fd.append(k, v));
  return fd;
}

function applyInspectResponse(w, data, fromMapping) {
  w.inspect = data;
  w.rawColumns = safeArr(data.source_columns);
  w.rawPreview = safeArr(data.raw_preview);
  w.rawRows = data.raw_rows ?? 0;
  const suggested = data.suggested_map && typeof data.suggested_map === "object" ? data.suggested_map : {};
  const next = {};
  WIZ_FIELDS.forEach(([canonical]) => {
    const cur = w.mapping[canonical];
    const sug = suggested[canonical];
    if (fromMapping && cur && w.rawColumns.includes(cur)) next[canonical] = cur;
    else if (sug && w.rawColumns.includes(sug)) next[canonical] = sug;
    else next[canonical] = "";
  });
  w.mapping = next;
  if (data.validated || data.ok) {
    w.inspectError = "";
    w.mapError = "";
    w.step = 3;
  } else if (data.needs_mapping) {
    w.mapError = data.error || "Revisa el mapeo de columnas.";
    w.inspectError = "";
    w.step = 2;
  } else {
    w.step = 1;
    w.inspectError = data.error || "El archivo no superó la validación de integridad.";
  }
}

async function inspectWizardFile(fromMapping = false) {
  const w = state.wizard;
  if (w.inspectLoading) return;
  if (!w.file) {
    w.inspectError = "Selecciona un archivo primero.";
    renderWizard();
    return;
  }
  w.inspectLoading = true;
  if (fromMapping) w.mapError = "";
  else w.inspectError = "";
  renderWizard();
  try {
    const res = await fetch("/api/data/inspect", { method: "POST", body: wizardFormData(fromMapping) });
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    if (state.wizard !== w) return;
    w.inspectLoading = false;
    if (!res.ok) {
      const msg = typeof body.detail === "string" ? body.detail : "No se pudo inspeccionar el archivo";
      if (fromMapping) w.mapError = msg;
      else w.inspectError = msg;
      renderWizard();
      return;
    }
    applyInspectResponse(w, body || {}, fromMapping);
    renderWizard();
  } catch (err) {
    if (state.wizard !== w) return;
    w.inspectLoading = false;
    if (fromMapping) w.mapError = err.message;
    else w.inspectError = err.message;
    renderWizard();
  }
}

async function ingestWizardFile() {
  const w = state.wizard;
  if (w.ingestLoading) return;
  const symbol = String(w.symbol || "").trim().toUpperCase();
  if (!symbol || !/^[A-Z0-9._-]+$/.test(symbol) || symbol.includes("..")) {
    w.ingestError = "Símbolo inválido. Usa letras, números, punto, guion o guion bajo (sin '..').";
    renderWizard();
    return;
  }
  w.symbol = symbol;
  w.ingestLoading = true;
  w.ingestError = "";
  renderWizard();
  const fd = wizardFormData(true, { symbol, splits_dividends_adjusted: w.adjusted ? "true" : "false" });
  try {
    const res = await fetch("/api/data/upload", { method: "POST", body: fd });
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    if (state.wizard !== w) return;
    w.ingestLoading = false;
    if (!res.ok) {
      w.ingestError = typeof body.detail === "string" ? body.detail : "Error al ingestar el archivo";
      renderWizard();
      return;
    }
    w.ingestResult = body.metadata || {};
    w.step = 5;
    renderWizard();
    showToast(`Dataset ${w.ingestResult.symbol || symbol} ingestado correctamente.`);
    try {
      await refreshOverview(state.selectedExpId);
    } catch {
      /* el refresco del catálogo no debe bloquear el resultado */
    }
  } catch (err) {
    if (state.wizard !== w) return;
    w.ingestLoading = false;
    w.ingestError = err.message;
    renderWizard();
  }
}

function wizStepFileHtml(w) {
  const hasFile = Boolean(w.file);
  const dropTitle = hasFile ? escapeHtml(w.file.name) : "Arrastra tu archivo aquí o haz clic para seleccionar";
  const dropSub = hasFile
    ? `${fmtNum(w.file.size / 1024, 1)} KB · clic para reemplazar`
    : "CSV · XLSX · Parquet — máximo 60 MB";
  return `<p class="wiz-lead">Sube un archivo OHLCV. Se valida su integridad (OHLC coherente, timestamps, duplicados) sin persistir nada hasta que confirmes la ingesta.</p>
    <label class="wiz-dropzone${hasFile ? " has-file" : ""}" id="wiz-dropzone" for="wiz-file">
      <input type="file" id="wiz-file" accept="${WIZ_ACCEPT.join(",")}" />
      <span class="wiz-drop-icon" aria-hidden="true"><svg viewBox="0 0 24 24" width="26" height="26" fill="none"><path d="M12 16V5M7.5 9.2L12 4.7l4.5 4.5M4 17.5v1.8c0 .7.5 1.2 1.2 1.2h13.6c.7 0 1.2-.5 1.2-1.2v-1.8" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg></span>
      <span class="wiz-drop-title">${dropTitle}</span>
      <span class="wiz-drop-sub">${dropSub}</span>
    </label>
    <div class="wiz-grid cols-3">
      <label class="field"><span>Mercado destino</span>
        <select class="control" id="wiz-market">${marketOptionsHtml(w.market)}</select>
      </label>
      <label class="field"><span>Zona horaria de origen</span>
        <input class="control mono" id="wiz-tz" value="${escapeHtml(w.timezone)}" placeholder="UTC" autocomplete="off" spellcheck="false" />
      </label>
      <div class="field"><span>Ajuste de precios</span>
        <label class="check-line" style="padding:8px 0"><input type="checkbox" id="wiz-adj"${w.adjusted ? " checked" : ""} /><span>Ajustado por splits y dividendos</span></label>
      </div>
    </div>
    ${w.inspectError ? `<div class="wiz-error" role="alert">${escapeHtml(w.inspectError)}</div>` : ""}`;
}

function wizStepMapHtml(w) {
  const cols = w.rawColumns || [];
  const rows = WIZ_FIELDS.map(([canonical, label, required]) => {
    const cur = w.mapping[canonical] || "";
    const opts =
      `<option value="">— Sin mapear —</option>` +
      cols
        .map((c) => `<option value="${escapeHtml(c)}"${c === cur ? " selected" : ""}>${escapeHtml(c)}</option>`)
        .join("");
    return `<div class="wiz-map-row">
      <label class="wiz-map-label" for="wiz-map-${canonical}"><span>${escapeHtml(label)}</span><span class="${required ? "wiz-req" : "wiz-opt"}">${required ? "obligatoria" : "opcional"}</span></label>
      <select class="control" id="wiz-map-${canonical}" data-map-target="${canonical}">${opts}</select>
    </div>`;
  }).join("");
  let table = "";
  if (w.rawPreview.length) {
    const pcols = cols.length ? cols : Object.keys(w.rawPreview[0]);
    table = `<div><div class="sample-title"><span class="mono">Vista cruda</span><span>· ${fmtInt(w.rawRows)} filas · ${pcols.length} columnas</span></div>
      <div class="wiz-table-wrap"><table class="data-table compact"><thead><tr>${pcols
        .map((c) => `<th>${escapeHtml(c)}</th>`)
        .join("")}</tr></thead>
      <tbody>${w.rawPreview
        .slice(0, 8)
        .map(
          (r) =>
            `<tr>${pcols
              .map((c) => {
                const v = r[c];
                const txt = v === null || v === undefined ? "—" : typeof v === "number" ? formatSampleCell(v) : String(v);
                return `<td class="mono">${escapeHtml(txt)}</td>`;
              })
              .join("")}</tr>`
        )
        .join("")}</tbody></table></div></div>`;
  }
  return `<p class="wiz-lead">El auto-mapeo no cubrió todas las columnas obligatorias (timestamp, open, high, low, close). Asigna manualmente cada campo a la columna correspondiente del archivo.</p>
    <div class="wiz-map-grid">${rows}</div>
    <div class="wiz-error" id="wiz-map-error" role="alert"${w.mapError ? "" : " hidden"}>${escapeHtml(w.mapError || "")}</div>
    ${table}`;
}

/* ===== part_06c_wizard_render.js ===== */
function wizStepValidateHtml(w) {
  const ins = w.inspect || {};
  const q = ins.quality || null;
  const stats = ins.stats || {};
  const grade = q?.quality_grade || "—";
  const gLetter = String(grade).toUpperCase();
  const gCls = gLetter === "A" ? "pass" : gLetter === "D" ? "fail" : "warn";
  const issues = safeArr(q?.issues);
  const issueHtml = issues.length
    ? `<div class="issue-list">${issues
        .map(
          (it) =>
            `<div class="issue-row"><span class="issue-dot ${it.severity === "warn" || it.severity === "fail" ? it.severity : "info"}"></span><span>${escapeHtml(it.label || it.code || "Aviso")}</span><span class="issue-count">${escapeHtml(fmtSmallCount(it.count))}</span></div>`
        )
        .join("")}</div>`
    : `<div class="drawer-empty" style="padding:10px">Sin incidencias de calidad detectadas.</div>`;
  const sample = safeArr(ins.sample_head);
  let sampleHtml = "";
  if (sample.length) {
    const cols = Object.keys(sample[0]);
    sampleHtml = `<div><div class="sample-title"><span class="mono">Primeras filas limpias</span><span>· ${sample.length} de ${fmtInt(ins.rows)}</span></div>
      <div class="wiz-table-wrap"><table class="data-table compact"><thead><tr>${cols
        .map((c) => `<th class="${c === cols[0] ? "" : "num"}">${escapeHtml(c)}</th>`)
        .join("")}</tr></thead><tbody>${sample
        .map(
          (r) =>
            `<tr>${cols
              .map((c) => {
                const v = r[c];
                return `<td class="${c === cols[0] ? "mono" : "num"}">${escapeHtml(c === cols[0] ? v ?? "—" : formatSampleCell(v))}</td>`;
              })
              .join("")}</tr>`
        )
        .join("")}</tbody></table></div></div>`;
  }
  return `<p class="wiz-lead">El archivo superó la validación de integridad OHLCV. Revisa la calidad detectada antes de definir la identidad del dataset.</p>
    <div class="quality-hero">
      <div class="quality-gauge">${qualityGaugeSvg(q?.quality_score, grade)}</div>
      <div class="quality-hero-text">
        <span class="eyebrow mono" style="margin:0">CALIDAD PREVIA A LA INGESTA</span>
        <span class="quality-hero-grade ${gCls}">Grado ${escapeHtml(grade)} · ${isNum(q?.quality_score) ? fmtNum(q.quality_score, 1) : "—"}/100</span>
        <span class="hint">${escapeHtml(ins.original_filename || w.file?.name || "")} · ${escapeHtml(ins.profile || w.market)} · ${fmtInt(ins.periods_per_year)} barras/año</span>
      </div>
    </div>
    <div class="info-grid">
      ${drawerInfoCell("Filas válidas", fmtInt(ins.rows))}
      ${drawerInfoCell("Rango UTC", `${fmtShortDate(ins.start_utc)} → ${fmtShortDate(ins.end_utc)}`)}
      ${drawerInfoCell("Cobertura", isNum(q?.coverage_pct) ? `${fmtNum(q.coverage_pct, 1)}%` : "—")}
      ${drawerInfoCell("Span temporal", isNum(q?.span_days) ? `${fmtNum(q.span_days, 1)} días` : "—")}
      ${drawerInfoCell("Duplicados eliminados", fmtInt(stats.duplicates_removed))}
      ${drawerInfoCell("Huecos / outliers", `${fmtInt(stats.missing_gaps_detected)} / ${fmtInt(stats.outliers_flagged)}`)}
    </div>
    <div class="drawer-section">
      <div class="drawer-section-title">Incidencias detectadas (${issues.length})</div>
      ${issueHtml}
    </div>
    ${sampleHtml}`;
}

function wizStepIdentityHtml(w) {
  const existing = existingDatasetSymbols();
  const sym = String(w.symbol || "").toUpperCase();
  const willReplace = existing.has(sym.trim());
  const ins = w.inspect || {};
  return `<p class="wiz-lead">Define la identidad con la que el Parquet se guardará en <span class="mono">datos/procesado</span> y su metadata en <span class="mono">datos/metadata</span>.</p>
    <div class="wiz-grid">
      <label class="field"><span>Símbolo del dataset</span>
        <input class="control mono" id="wiz-symbol" value="${escapeHtml(sym)}" placeholder="AAPL, BTC_USD, SPY…" autocomplete="off" spellcheck="false" />
        <small class="hint">Se normaliza a mayúsculas. Solo letras, números, punto, guion y guion bajo.</small>
      </label>
      <div class="field"><span>Mercado y calendario</span>
        <div class="wiz-table-wrap" style="max-height:none;padding:8px 10px">
          <div class="mono" style="font-size:11.5px;color:var(--ink-2)">${escapeHtml(w.market)} · ${escapeHtml(ins.profile || w.market)} · ${fmtInt(ins.periods_per_year)} barras/año</div>
          <div class="mono" style="font-size:11px;color:var(--ink-3);margin-top:3px">${fmtInt(ins.rows)} barras · ${escapeHtml(fmtShortDate(ins.start_utc))} → ${escapeHtml(fmtShortDate(ins.end_utc))}</div>
        </div>
      </div>
    </div>
    <div class="wiz-info" id="wiz-overwrite-note"${willReplace ? "" : " hidden"}>Ya existe un dataset con símbolo <b>${escapeHtml(sym.trim())}</b>. Al ingestar se reemplazarán su Parquet procesado y su metadata SHA-256.</div>
    ${w.ingestError ? `<div class="wiz-error" role="alert">${escapeHtml(w.ingestError)}</div>` : ""}`;
}

function wizStepResultHtml(w) {
  const m = w.ingestResult || {};
  return `<div class="wiz-success">
      <div class="wiz-success-icon" aria-hidden="true">✓</div>
      <h3 class="wiz-success-title">${escapeHtml(m.symbol || w.symbol)} listo en el catálogo</h3>
      <p class="wiz-success-sub">Parquet normalizado a UTC y sellado con SHA-256. Ya puedes usarlo en un backtest o revisar su ficha completa.</p>
    </div>
    <div class="info-grid">
      ${drawerInfoCell("Símbolo", m.symbol || w.symbol || "—")}
      ${drawerInfoCell("Mercado", m.market || w.market || "—")}
      ${drawerInfoCell("Barras", fmtInt(m.row_count))}
      ${drawerInfoCell("Rango UTC", `${fmtShortDate(m.start_utc)} → ${fmtShortDate(m.end_utc)}`)}
      ${drawerInfoCell("Duplicados / huecos / outliers", `${fmtInt(m.duplicates_removed)} / ${fmtInt(m.missing_gaps_detected)} / ${fmtInt(m.outliers_flagged)}`)}
      ${drawerInfoCell("Fuente", m.source_file || w.file?.name || "—")}
    </div>
    <div class="sha-box"><code>${escapeHtml(m.sha256 || "—")}</code>${m.sha256 ? `<button type="button" class="btn btn-ghost btn-xs" data-copy-sha="${escapeHtml(m.sha256)}">Copiar</button>` : ""}</div>`;
}

function wizFootHtml(w) {
  const stepLabel = `<span class="hint">Paso ${w.step} de 5</span>`;
  const btn = (action, label, cls = "btn btn-ghost", disabled = false) =>
    `<button type="button" class="${cls}" data-wiz-action="${action}"${disabled ? " disabled" : ""}>${label}</button>`;
  if (w.step === 1) {
    return `${stepLabel}<div class="modal-foot-actions">${btn("cancel", "Cancelar")}${btn("inspect", w.inspectLoading ? "Validando…" : "Validar archivo →", "btn btn-primary", w.inspectLoading || !w.file)}</div>`;
  }
  if (w.step === 2) {
    return `${stepLabel}<div class="modal-foot-actions">${btn("back1", "← Volver")}${btn("map-submit", w.inspectLoading ? "Validando…" : "Validar mapeo →", "btn btn-primary", w.inspectLoading)}</div>`;
  }
  if (w.step === 3) {
    return `${stepLabel}<div class="modal-foot-actions">${btn("back2", "← Mapeo")}${btn("to-identity", "Continuar a identidad →", "btn btn-primary")}</div>`;
  }
  if (w.step === 4) {
    return `${stepLabel}<div class="modal-foot-actions">${btn("back3", "← Validación")}${btn("ingest", w.ingestLoading ? "Ingestando…" : "Ingestar dataset", "btn btn-primary", w.ingestLoading)}</div>`;
  }
  return `${stepLabel}<div class="modal-foot-actions">${btn("upload-another", "Subir otro archivo")}${btn("done-open-drawer", "Ver ficha del dataset", "btn btn-primary")}</div>`;
}

function bindWizardDropzone() {
  const dz = document.getElementById("wiz-dropzone");
  if (!dz) return;
  ["dragenter", "dragover"].forEach((ev) =>
    dz.addEventListener(ev, (e) => {
      e.preventDefault();
      dz.classList.add("dragover");
    })
  );
  ["dragleave", "dragend"].forEach((ev) => dz.addEventListener(ev, () => dz.classList.remove("dragover")));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    const f = e.dataTransfer?.files?.[0];
    if (f) setWizardFile(f);
  });
}

function renderWizard() {
  const w = state.wizard;
  document.querySelectorAll("#wiz-steps li").forEach((li) => {
    const n = Number(li.dataset.wstep);
    li.classList.toggle("active", n === w.step);
    li.classList.toggle("done", n < w.step);
  });
  const body = document.getElementById("wizard-body");
  const foot = document.getElementById("wizard-footer");
  if (!body || !foot) return;
  const renderers = {
    1: wizStepFileHtml,
    2: wizStepMapHtml,
    3: wizStepValidateHtml,
    4: wizStepIdentityHtml,
    5: wizStepResultHtml,
  };
  body.innerHTML = (renderers[w.step] || renderers[1])(w);
  foot.innerHTML = wizFootHtml(w);
  body.scrollTop = 0;
  if (w.step === 1) bindWizardDropzone();
}

function handleWizardAction(action) {
  const w = state.wizard;
  if (action === "cancel") {
    closeUploadModal();
    return;
  }
  if (action === "inspect") {
    inspectWizardFile(false);
    return;
  }
  if (action === "map-submit") {
    inspectWizardFile(true);
    return;
  }
  if (action === "back1") {
    w.step = 1;
    w.mapError = "";
    renderWizard();
    return;
  }
  if (action === "back2") {
    w.step = 2;
    renderWizard();
    return;
  }
  if (action === "to-identity") {
    w.step = 4;
    w.ingestError = "";
    renderWizard();
    return;
  }
  if (action === "back3") {
    w.step = 3;
    renderWizard();
    return;
  }
  if (action === "ingest") {
    ingestWizardFile();
    return;
  }
  if (action === "upload-another") {
    const market = w.market;
    const timezone = w.timezone;
    state.wizard = freshWizardState();
    state.wizard.market = market;
    state.wizard.timezone = timezone;
    renderWizard();
    return;
  }
  if (action === "done-open-drawer") {
    const sym = w.ingestResult?.symbol || w.symbol;
    closeUploadModal();
    if (sym) {
      switchView("data");
      openDatasetDrawer(sym);
    }
  }
}

function handleWizardChange(e) {
  const t = e.target;
  const w = state.wizard;
  if (!t) return;
  if (t.id === "wiz-file") {
    setWizardFile(t.files && t.files[0]);
    return;
  }
  if (t.id === "wiz-market") {
    w.market = t.value;
    return;
  }
  if (t.id === "wiz-tz") {
    w.timezone = t.value;
    return;
  }
  if (t.id === "wiz-adj") {
    w.adjusted = t.checked;
    return;
  }
  if (t.id === "wiz-symbol") {
    w.symbol = t.value.toUpperCase();
    const note = document.getElementById("wiz-overwrite-note");
    if (note) {
      const sym = w.symbol.trim();
      const will = existingDatasetSymbols().has(sym);
      note.hidden = !will;
      if (will) {
        note.innerHTML = `Ya existe un dataset con símbolo <b>${escapeHtml(sym)}</b>. Al ingestar se reemplazarán su Parquet procesado y su metadata SHA-256.`;
      }
    }
    return;
  }
  if (t.dataset && t.dataset.mapTarget) {
    w.mapping[t.dataset.mapTarget] = t.value;
    const err = document.getElementById("wiz-map-error");
    if (err) err.hidden = true;
  }
}

/* ===== part_06d_synthetic_modal.js ===== */
/* ============================================================
   Generador sintético (modal con vista previa en vivo)
   ============================================================ */

function validDatasetSymbol(s) {
  return /^[A-Z0-9._-]+$/.test(s) && !s.includes("..");
}

function apiDetailMsg(detail, fallback) {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length) {
    const parts = detail.map((d) => {
      const loc = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : "";
      return `${loc ? `${loc}: ` : ""}${d.msg || ""}`.trim();
    });
    const joined = parts.filter(Boolean).join(" · ");
    if (joined) return joined;
  }
  return fallback;
}

function ensureSelectValue(sel, val) {
  if (!sel || !val) return;
  if (!Array.from(sel.options).some((o) => o.value === val)) {
    sel.insertAdjacentHTML("beforeend", `<option value="${escapeHtml(val)}">${escapeHtml(val)}</option>`);
  }
  sel.value = val;
}

function readSynForm() {
  const rawSymbols = String(document.getElementById("g-symbols")?.value || "")
    .split(",")
    .map((s) => s.trim().toUpperCase())
    .filter(Boolean);
  const symbols = Array.from(new Set(rawSymbols));
  const invalid = symbols.filter((s) => !validDatasetSymbol(s));
  const barsRaw = Number(document.getElementById("g-bars")?.value);
  const corrRaw = Number(document.getElementById("g-corr")?.value);
  const seedRaw = Number(document.getElementById("g-seed")?.value);
  return {
    symbols,
    invalid,
    market: document.getElementById("g-market")?.value || "cripto",
    preset: document.getElementById("g-preset")?.value || "regime",
    bars: Number.isFinite(barsRaw) ? clamp(Math.round(barsRaw), 250, 5000) : 900,
    seed: Number.isFinite(seedRaw) ? Math.round(seedRaw) : 42,
    corr: Number.isFinite(corrRaw) ? clamp(corrRaw, 0, 0.95) : 0.35,
  };
}

function updateGPresetHint() {
  const presets = safeArr(state.overview?.synthetic_presets);
  const sel = document.getElementById("g-preset");
  const hint = document.getElementById("g-preset-hint");
  if (!hint) return;
  const p = presets.find((x) => x.name === sel?.value);
  if (!p) {
    hint.textContent = "";
    return;
  }
  const extra = [];
  if (isNum(p.drift_annual)) extra.push(`deriva anual ${fmtPct(p.drift_annual, 1)}`);
  if (isNum(p.vol_annual)) extra.push(`vol anual ${fmtPct(p.vol_annual, 1)}`);
  if (isNum(p.tail_df)) extra.push(`colas t(${fmtNum(p.tail_df, 0)})`);
  hint.textContent = `${p.label || p.name}: ${p.description || ""}${extra.length ? ` · ${extra.join(" · ")}` : ""}`;
}

function updateSynOverwriteNote() {
  const note = document.getElementById("syn-overwrite-note");
  if (!note) return;
  const f = readSynForm();
  const existing = existingDatasetSymbols();
  const overlap = f.symbols.filter((s) => existing.has(s));
  if (overlap.length) {
    note.hidden = false;
    note.innerHTML = `Ya existen datasets para <b>${escapeHtml(overlap.join(", "))}</b>. Al generar se pedirá confirmación y se reemplazarán su Parquet y metadata SHA-256.`;
  } else {
    note.hidden = true;
    note.textContent = "";
  }
}

function renderSynPreview() {
  const wrap = document.getElementById("syn-preview");
  if (!wrap) return;
  const p = state.synPreview;
  if (!p) return;
  const corr = isNum(p.avg_realized_correlation) ? Number(p.avg_realized_correlation).toFixed(3) : "—";
  const summary = `<div class="syn-summary-line">
    <span>Preset <b>${escapeHtml(p.preset)}</b></span>
    <span><b>${fmtInt(p.n_bars)}</b> barras</span>
    <span><b>${fmtInt(p.periods_per_year)}</b>/año</span>
    <span>corr objetivo <b>${fmtNum(p.correlation_target, 2)}</b></span>
    <span>corr realizada <b>${corr}</b></span>
    <span>seed <b>${escapeHtml(p.seed)}</b></span>
  </div>`;
  const cards = safeArr(p.symbols)
    .map((s) => {
      const ret = isNum(s.total_return_pct) ? Number(s.total_return_pct) : null;
      return `<div class="syn-card">
        <span class="syn-card-symbol">${escapeHtml(s.symbol)}</span>
        <div class="syn-card-spark">${sparklineSvg(s.sparkline, { color: SVG.synth, width: 138, height: 36 })}</div>
        <div class="syn-card-stats">
          <span>ret <b class="${ret === null ? "" : ret >= 0 ? "pos" : "neg"}">${ret === null ? "—" : `${ret >= 0 ? "+" : ""}${fmtNum(ret, 1)}%`}</b></span>
          <span>vol <b>${isNum(s.volatility_annual_pct) ? `${fmtNum(s.volatility_annual_pct, 1)}%` : "—"}</b></span>
          <span>mdd <b class="neg">${isNum(s.max_drawdown_pct) ? `${fmtNum(s.max_drawdown_pct, 1)}%` : "—"}</b></span>
          <span>skew <b>${fmtNum(s.skewness, 2)}</b></span>
          <span>kurt <b>${fmtNum(s.kurtosis_excess, 1)}</b></span>
        </div>
      </div>`;
    })
    .join("");
  wrap.innerHTML = summary + cards;
}

function scheduleSynPreview(delay = 350) {
  clearTimeout(state.synPreviewTimer);
  state.synPreviewTimer = setTimeout(() => {
    state.synPreviewTimer = null;
    fetchSynPreview();
  }, delay);
}

async function fetchSynPreview() {
  const wrap = document.getElementById("syn-preview");
  if (!wrap) return;
  const f = readSynForm();
  state.synPreviewSeq += 1;
  const seq = state.synPreviewSeq;
  if (state.synPreviewAbort) {
    try {
      state.synPreviewAbort.abort();
    } catch {
      /* noop */
    }
    state.synPreviewAbort = null;
  }
  if (!f.symbols.length) {
    state.synPreview = null;
    wrap.innerHTML = `<div class="syn-preview-placeholder">Indica al menos un símbolo para ver la vista previa.</div>`;
    return;
  }
  if (f.invalid.length) {
    state.synPreview = null;
    wrap.innerHTML = `<div class="syn-preview-placeholder">Símbolo(s) no válidos: ${escapeHtml(f.invalid.join(", "))}. Usa letras, números, punto, guion o guion bajo (sin “..”).</div>`;
    return;
  }
  const ctrl = new AbortController();
  state.synPreviewAbort = ctrl;
  if (!state.synPreview) wrap.innerHTML = `<div class="syn-preview-placeholder">Calculando previsualización…</div>`;
  try {
    const res = await fetch("/api/synthetic/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbols: f.symbols,
        market_profile: f.market,
        preset: f.preset,
        n_bars: f.bars,
        seed: f.seed,
        correlation: f.corr,
      }),
      signal: ctrl.signal,
    });
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    if (seq !== state.synPreviewSeq) return;
    if (!res.ok) throw new Error(apiDetailMsg(body.detail, "No se pudo calcular la vista previa"));
    state.synPreview = body;
    renderSynPreview();
  } catch (err) {
    if (err.name === "AbortError" || seq !== state.synPreviewSeq) return;
    wrap.innerHTML = `<div class="syn-preview-placeholder">${escapeHtml(err.message || "No se pudo calcular la vista previa")}</div>`;
  }
}

function openSyntheticModal() {
  const modal = document.getElementById("synthetic-modal");
  if (!modal) return;
  ensureSelectValue(document.getElementById("g-market"), document.getElementById("f-market")?.value || "cripto");
  ensureSelectValue(document.getElementById("g-preset"), document.getElementById("f-preset")?.value || "regime");
  const set = (id, v) => {
    const el = document.getElementById(id);
    if (el) el.value = v;
  };
  set("g-symbols", document.getElementById("f-symbols")?.value || "ACTIVO_A, ACTIVO_B, ACTIVO_C");
  set("g-bars", document.getElementById("f-nbars")?.value || "900");
  set("g-seed", document.getElementById("f-seed")?.value || "42");
  set("g-corr", document.getElementById("f-corr")?.value || "0.35");
  const status = document.getElementById("synthetic-status");
  if (status) {
    status.hidden = true;
    status.textContent = "";
    status.className = "run-status mono";
  }
  state.synPreview = null;
  const prev = document.getElementById("syn-preview");
  if (prev) prev.innerHTML = `<div class="syn-preview-placeholder">Calculando previsualización…</div>`;
  modal.hidden = false;
  updateGPresetHint();
  updateSynOverwriteNote();
  fetchSynPreview();
}

function closeSyntheticModal() {
  const modal = document.getElementById("synthetic-modal");
  if (modal) modal.hidden = true;
  clearTimeout(state.synPreviewTimer);
  state.synPreviewTimer = null;
  if (state.synPreviewAbort) {
    try {
      state.synPreviewAbort.abort();
    } catch {
      /* noop */
    }
    state.synPreviewAbort = null;
  }
  state.synPreviewSeq += 1;
}

/* ===== part_06e_synthetic_generate.js ===== */
async function generateSyntheticFromModal(e) {
  if (e) e.preventDefault();
  if (state.synGenerating) return;
  const f = readSynForm();
  const status = document.getElementById("synthetic-status");
  const btn = document.getElementById("btn-generate-synthetic");
  const fail = (msg) => {
    if (status) {
      status.hidden = false;
      status.className = "run-status mono error";
      status.textContent = msg;
    }
    showToast(msg, true);
  };
  if (!f.symbols.length) {
    fail("Indica al menos un símbolo.");
    return;
  }
  if (f.invalid.length) {
    fail(`Símbolo(s) no válidos: ${f.invalid.join(", ")}`);
    return;
  }
  const existing = existingDatasetSymbols();
  const overlap = f.symbols.filter((s) => existing.has(s));
  let overwrite = false;
  if (overlap.length) {
    overwrite = await askConfirm({
      eyebrow: "REEMPLAZAR DATASETS",
      title: overlap.length === 1 ? `¿Reemplazar ${overlap[0]}?` : `¿Reemplazar ${overlap.length} datasets?`,
      message:
        "Ya existen datasets con esos símbolos. Al continuar se reemplazarán su Parquet procesado y su metadata SHA-256 por los nuevos datos sintéticos.",
      details: `Símbolos afectados: ${overlap.join(", ")}\nPreset ${f.preset} · ${f.bars} barras · semilla ${f.seed} · correlación ${f.corr}`,
      confirmLabel: "Reemplazar y generar",
      danger: true,
    });
    if (!overwrite) return;
  }
  state.synGenerating = true;
  if (btn) btn.disabled = true;
  if (status) {
    status.hidden = false;
    status.className = "run-status mono";
    status.textContent = "Generando y sellando Parquet sintético…";
  }
  try {
    const res = await fetch("/api/synthetic/materialize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbols: f.symbols,
        market_profile: f.market,
        preset: f.preset,
        n_bars: f.bars,
        seed: f.seed,
        correlation: f.corr,
        overwrite,
      }),
    });
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    if (!res.ok) throw new Error(apiDetailMsg(body.detail, "No se pudieron generar los datasets"));
    const datasets = safeArr(body.datasets);
    const syms = datasets.map((d) => `${d.symbol} (${d.row_count})`).join(", ");
    if (status) {
      status.className = "run-status mono ok";
      status.textContent = `OK ${body.preset}: ${syms}`;
    }
    showToast(`Datasets sintéticos guardados: ${syms}`);
    closeSyntheticModal();
    await refreshOverview(state.selectedExpId);
    const first = datasets[0]?.symbol;
    if (first) openDatasetDrawer(first);
  } catch (err) {
    if (status) {
      status.className = "run-status mono error";
      status.textContent = err.message;
    }
    showToast(err.message, true);
  } finally {
    state.synGenerating = false;
    const b = document.getElementById("btn-generate-synthetic");
    if (b) b.disabled = false;
  }
}

/* ===== part_07_refresh_overview.js ===== */
/* ============================================================
   Estado global / overview
   ============================================================ */

async function refreshOverview(selectExpId = null) {
  const ov = await apiGet("/api/overview");
  state.overview = ov;

  const trials = document.getElementById("nav-trials-count");
  if (trials) trials.textContent = ov.n_trials_total;
  const railSummary = document.getElementById("rail-summary");
  if (railSummary) railSummary.textContent = `${ov.pass_count} PASS · ${ov.fail_count} FAIL`;

  // Mercados (preservar selección previa si existe)
  const mktNames = safeArr(ov.markets).map((m) => m.name);
  const fallbackMkt = mktNames.includes("cripto") ? "cripto" : mktNames[0] || "cripto";
  const fillMarketSelect = (id) => {
    const sel = document.getElementById(id);
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = safeArr(ov.markets)
      .map((m) => `<option value="${escapeHtml(m.name)}">${escapeHtml(m.name)} (${m.periods_per_year}/año)</option>`)
      .join("");
    sel.value = mktNames.includes(prev) ? prev : fallbackMkt;
  };
  fillMarketSelect("f-market");
  fillMarketSelect("g-market");
  fillPresetSelects(ov.synthetic_presets || []);
  renderLocalDatasetChips();

  const stratSel = document.getElementById("f-strategy");
  const prevStrat = stratSel.value;
  stratSel.innerHTML = safeArr(ov.strategies)
    .map((s) => {
      const lbl = ov.strategy_schemas?.[s]?.label || s;
      return `<option value="${escapeHtml(s)}">${escapeHtml(lbl)}</option>`;
    })
    .join("");
  stratSel.value = safeArr(ov.strategies).includes(prevStrat) ? prevStrat : safeArr(ov.strategies)[0] || "";
  renderStrategyParams(stratSel.value);

  // Registry strategy filter
  const regStrat = document.getElementById("reg-strategy");
  if (regStrat) {
    const prevRegStrat = regStrat.value;
    regStrat.innerHTML =
      `<option value="all">Estrategia: Todas</option>` +
      safeArr(ov.strategies).map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");
    regStrat.value = safeArr(ov.strategies).includes(prevRegStrat) ? prevRegStrat : "all";
  }

  // Experiment selector
  const expSel = document.getElementById("exp-selector");
  if (expSel) {
    expSel.innerHTML = safeArr(ov.runs)
      .map(
        (r) =>
          `<option value="${escapeHtml(r.exp_id)}">#${r.trial_id} · ${escapeHtml(r.verdict)} · ${escapeHtml(r.experiment_name)}</option>`
      )
      .join("");
  }

  // Recent runs rail
  const recent = document.getElementById("recent-runs");
  if (recent) {
    recent.innerHTML = ov.runs.length
      ? ov.runs
          .slice(0, 8)
          .map(
            (r) => `
        <button type="button" class="recent-btn" data-exp-id="${escapeHtml(r.exp_id)}">
          <div class="recent-top">
            <span class="recent-name">${escapeHtml(r.experiment_name)}</span>
            <span class="badge ${r.verdict === "PASS" ? "pass" : "fail"}">${escapeHtml(r.verdict)}</span>
          </div>
          <div class="recent-meta mono">#${r.trial_id} · SR ${fmtNum(r.sharpe, 2)} · ${fmtPct(r.total_return, 1)}</div>
        </button>`
          )
          .join("")
      : `<div style="padding:4px 8px;font-size:11px;color:var(--ink-4)">Sin corridas aún</div>`;
    recent.querySelectorAll(".recent-btn").forEach((b) => {
      b.addEventListener("click", () => {
        switchView("report");
        loadExperiment(b.dataset.expId);
      });
    });
  }

  // Catálogo de datos locales (tarjetas, KPIs, filtros)
  renderDataView();
  const drawerLayer = document.getElementById("dataset-drawer");
  if (drawerLayer && !drawerLayer.hidden && state.drawer.symbol) {
    openDatasetDrawer(state.drawer.symbol, { preserveTab: true, silent: true });
  }

  // Compare selectors
  const cmpOpts = safeArr(ov.runs)
    .map(
      (r) =>
        `<option value="${escapeHtml(r.exp_id)}">#${r.trial_id} · ${escapeHtml(r.verdict)} · ${escapeHtml(r.experiment_name)} (${escapeHtml(r.strategy_name)})</option>`
    )
    .join("");
  const cmpA = document.getElementById("cmp-a");
  const cmpB = document.getElementById("cmp-b");
  if (cmpA) cmpA.innerHTML = cmpOpts;
  if (cmpB) {
    const prevB = cmpB.value;
    cmpB.innerHTML = cmpOpts;
    if (ov.runs.length > 1) {
      cmpB.value = ov.runs.some((r) => r.exp_id === prevB) && prevB !== (cmpA && cmpA.value) ? prevB : ov.runs[1].exp_id;
    }
  }

  renderRegistryTable();
  const targetId = selectExpId || state.selectedExpId || (ov.runs[0] && ov.runs[0].exp_id) || null;
  await loadExperiment(targetId);
  checkHoldoutStatus();
}

/* ===== part_08a_wire_core.js ===== */
/* ============================================================
   Eventos de la interfaz
   ============================================================ */

function wireEvents() {
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.addEventListener("click", () => switchView(b.dataset.view));
  });
  document.querySelectorAll(".subtab").forEach((b) => {
    b.addEventListener("click", () => switchSubtab(b.dataset.subtab));
  });
  document.querySelectorAll("[data-chart-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-chart-mode]").forEach((x) => x.classList.remove("active"));
      btn.classList.add("active");
      state.chartMode = btn.dataset.chartMode;
      renderInteractiveEquityChart(state.selectedExpData?.equity_series || []);
    });
  });
  document.querySelectorAll("[data-chart-cat]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-chart-cat]").forEach((x) => x.classList.remove("active"));
      btn.classList.add("active");
      state.chartCategory = btn.dataset.chartCat;
      renderChartGallery();
    });
  });
  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = PRESETS[btn.dataset.preset];
      if (!p) return;
      document.querySelectorAll("[data-preset]").forEach((x) => x.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("f-ct").value = p.ct;
      document.getElementById("f-mc").value = p.mc;
      document.getElementById("f-wf").value = p.wf;
      document.getElementById("f-purge").value = p.purge;
      document.getElementById("f-embargo").value = p.embargo;
    });
  });

  document.getElementById("btn-go-run")?.addEventListener("click", () => switchView("run"));
  document.getElementById("btn-clone-exp")?.addEventListener("click", cloneCurrentExperiment);
  document.getElementById("exp-selector")?.addEventListener("change", (e) => loadExperiment(e.target.value));
  document.getElementById("f-strategy")?.addEventListener("change", (e) => renderStrategyParams(e.target.value));
  document.getElementById("btn-compare")?.addEventListener("click", runCompare);
  document.getElementById("f-preset")?.addEventListener("change", updatePresetHints);
  document.getElementById("btn-preview-synthetic")?.addEventListener("click", previewSynthetic);

  document.getElementById("f-name")?.addEventListener("input", () => {
    clearTimeout(holdoutTimer);
    holdoutTimer = setTimeout(checkHoldoutStatus, 250);
  });

  // Filtros en vivo
  ["tr-search", "tr-side", "tr-reason"].forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener("input", renderTradesTable);
    el.addEventListener("change", renderTradesTable);
  });
  ["reg-search", "reg-verdict", "reg-strategy"].forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener("input", renderRegistryTable);
    el.addEventListener("change", renderRegistryTable);
  });

  // Modo de datos en Run
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => setRunMode(btn.dataset.mode));
  });

  // Formulario de ejecución
  document.getElementById("run-form")?.addEventListener("submit", handleRunSubmit);

  // Lightbox
  document.getElementById("lightbox-close")?.addEventListener("click", closeLightbox);
  document.getElementById("lightbox-btn-close")?.addEventListener("click", closeLightbox);

  // Modal de confirmación
  document.getElementById("confirm-ok")?.addEventListener("click", () => resolveConfirm(true));
  document.getElementById("confirm-cancel")?.addEventListener("click", () => resolveConfirm(false));
  document.getElementById("confirm-x")?.addEventListener("click", () => resolveConfirm(false));
  document.querySelector("[data-confirm-cancel]")?.addEventListener("click", () => resolveConfirm(false));

  // Copiar SHA-256 (delegado: drawer, wizard, etc.)
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-copy-sha]");
    if (!btn) return;
    copyToClipboard(btn.dataset.copySha).then((ok) =>
      showToast(ok ? "SHA-256 copiado al portapapeles." : "No se pudo copiar el SHA-256.", !ok)
    );
  });

  // Escape con prioridad de capas
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const confirmModal = document.getElementById("confirm-modal");
    if (confirmModal && !confirmModal.hidden) {
      resolveConfirm(false);
      return;
    }
    const lightbox = document.getElementById("lightbox");
    if (lightbox && !lightbox.hidden) {
      closeLightbox();
      return;
    }
    const synModal = document.getElementById("synthetic-modal");
    if (synModal && !synModal.hidden) {
      closeSyntheticModal();
      return;
    }
    const uploadModal = document.getElementById("upload-modal");
    if (uploadModal && !uploadModal.hidden) {
      closeUploadModal();
      return;
    }
    const drawer = document.getElementById("dataset-drawer");
    if (drawer && !drawer.hidden) closeDrawer();
  });
}

/* ===== part_08b_wire_data.js ===== */
function wireDataEvents() {
  // Abrir modales / caminos del estado vacío
  ["btn-open-upload", "btn-empty-upload"].forEach((id) => {
    document.getElementById(id)?.addEventListener("click", openUploadModal);
  });
  ["btn-open-synthetic", "btn-empty-synthetic"].forEach((id) => {
    document.getElementById(id)?.addEventListener("click", openSyntheticModal);
  });
  document.getElementById("btn-empty-demo")?.addEventListener("click", () => switchView("run"));

  // Toolbar del catálogo
  document.getElementById("ds-search")?.addEventListener("input", (e) => {
    state.dsFilters.search = e.target.value;
    renderDataView();
  });
  document.querySelectorAll("#ds-type-pills [data-ds-type]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.dsFilters.type = btn.dataset.dsType;
      renderDataView();
    });
  });
  document.getElementById("ds-market-filter")?.addEventListener("change", (e) => {
    state.dsFilters.market = e.target.value;
    renderDataView();
  });
  document.getElementById("ds-sort")?.addEventListener("change", (e) => {
    state.dsFilters.sort = e.target.value;
    renderDataView();
  });
  document.getElementById("btn-clear-ds-filters")?.addEventListener("click", resetDsFilters);

  // Grid: clic en tarjeta abre la ficha; botones ejecutan acciones
  const grid = document.getElementById("datasets-grid");
  grid?.addEventListener("click", (e) => {
    const actionBtn = e.target.closest("[data-ds-action]");
    if (actionBtn) {
      e.stopPropagation();
      const sym = actionBtn.dataset.symbol;
      const action = actionBtn.dataset.dsAction;
      if (action === "use") useDatasetInBacktest(sym);
      else if (action === "delete") deleteDataset(sym);
      else openDatasetDrawer(sym);
      return;
    }
    const card = e.target.closest(".ds-card");
    if (card && card.dataset.symbol) openDatasetDrawer(card.dataset.symbol);
  });
  grid?.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    if (e.target.closest("[data-ds-action]")) return;
    const card = e.target.closest(".ds-card");
    if (card && card.dataset.symbol) {
      e.preventDefault();
      openDatasetDrawer(card.dataset.symbol);
    }
  });

  // Drawer de ficha
  document.getElementById("drawer-close")?.addEventListener("click", closeDrawer);
  document.querySelector("[data-close-drawer]")?.addEventListener("click", closeDrawer);
  document.getElementById("dataset-drawer")?.addEventListener("click", (e) => {
    const tabBtn = e.target.closest("[data-drawer-tab]");
    if (tabBtn) {
      state.drawer.tab = tabBtn.dataset.drawerTab;
      renderDrawer();
      return;
    }
    const actBtn = e.target.closest("[data-drawer-action]");
    if (actBtn) {
      const sym = state.drawer.symbol || state.drawer.data?.symbol;
      if (!sym) return;
      if (actBtn.dataset.drawerAction === "use") useDatasetInBacktest(sym);
      else if (actBtn.dataset.drawerAction === "delete") deleteDataset(sym);
    }
  });

  // Asistente de carga
  const uploadModal = document.getElementById("upload-modal");
  document.getElementById("wizard-close")?.addEventListener("click", closeUploadModal);
  uploadModal?.addEventListener("click", (e) => {
    if (e.target.closest("[data-close-upload]")) {
      closeUploadModal();
      return;
    }
    const btn = e.target.closest("[data-wiz-action]");
    if (btn && !btn.disabled) handleWizardAction(btn.dataset.wizAction);
  });
  uploadModal?.addEventListener("change", handleWizardChange);
  uploadModal?.addEventListener("input", (e) => {
    if (e.target?.id === "wiz-symbol" || e.target?.id === "wiz-tz") handleWizardChange(e);
  });

  // Generador sintético
  const synModal = document.getElementById("synthetic-modal");
  document.getElementById("synthetic-close")?.addEventListener("click", closeSyntheticModal);
  document.getElementById("btn-cancel-synthetic")?.addEventListener("click", closeSyntheticModal);
  document.getElementById("btn-refresh-syn-preview")?.addEventListener("click", () => fetchSynPreview());
  document.getElementById("synthetic-form")?.addEventListener("submit", generateSyntheticFromModal);
  synModal?.addEventListener("click", (e) => {
    if (e.target.closest("[data-close-synthetic]")) closeSyntheticModal();
  });
  synModal?.addEventListener("input", (e) => {
    const t = e.target;
    if (!t || t.tagName === "BUTTON") return;
    if (t.id === "g-preset") updateGPresetHint();
    updateSynOverwriteNote();
    scheduleSynPreview(350);
  });
  synModal?.addEventListener("change", (e) => {
    const t = e.target;
    if (!t || (t.id !== "g-preset" && t.id !== "g-market")) return;
    updateGPresetHint();
    updateSynOverwriteNote();
    scheduleSynPreview(120);
  });
}

(async function init() {
  wireEvents();
  wireDataEvents();
  wireLiveEvents();
  try {
    await refreshOverview();
  } catch (err) {
    showToast(`No se pudo conectar con la API local: ${err.message}`, true);
  }
})();

/* ===== part_live_trading.js ===== */
const liveState = {
  connected: false,
  ws: null,
  wsUrl: null,
  reconnectTimer: null,
  pollTimer: null,
};

function liveWsUrl() {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const host = window.location.host;
  return `${proto}//${host}/api/live/ws`;
}

function liveApiUrl(path) {
  return `/api/live${path}`;
}

async function liveFetchStatus() {
  try {
    const data = await apiGet(liveApiUrl("/status"));
    updateLiveStatusUI(data);
    return data;
  } catch (err) {
    // Silently ignore if not connected; UI shows disconnected state
    if (liveState.connected) {
      liveSetConnected(false);
      showToast("Conexión al venue perdida", true);
    }
    return null;
  }
}

async function liveFetchAccount() {
  try {
    const data = await apiGet(liveApiUrl("/account"));
    renderLiveAccount(data);
  } catch (err) {
    console.error("Error fetching account:", err);
  }
}

async function liveFetchPositions() {
  try {
    const data = await apiGet(liveApiUrl("/positions"));
    renderLivePositions(data);
    document.getElementById("live-kpi-positions").textContent = data.length;
  } catch (err) {
    console.error("Error fetching positions:", err);
  }
}

async function liveFetchOrders() {
  try {
    const data = await apiGet(liveApiUrl("/orders"));
    renderLiveOrders(data);
    document.getElementById("live-kpi-orders").textContent = `${data.length} órdenes`;
  } catch (err) {
    console.error("Error fetching orders:", err);
  }
}

async function liveRefreshAll() {
  await Promise.all([
    liveFetchStatus(),
    liveFetchAccount(),
    liveFetchPositions(),
    liveFetchOrders(),
  ]);
}

function liveSetConnected(connected) {
  liveState.connected = connected;
  const chip = document.getElementById("live-status-chip");
  const dot = document.getElementById("live-status-dot");
  const text = document.getElementById("live-status-text");
  const btnConnect = document.getElementById("btn-live-connect");
  const btnDisconnect = document.getElementById("btn-live-disconnect");
  const kpiConnected = document.getElementById("live-kpi-connected");
  const kpiVenue = document.getElementById("live-kpi-venue");
  const kpiMode = document.getElementById("live-kpi-mode");
  const kpiCapital = document.getElementById("live-kpi-capital");
  const kpiCurrency = document.getElementById("live-kpi-currency");
  const venueSelect = document.getElementById("live-venue-select");
  const modeSelect = document.getElementById("live-mode-select");
  const wsStatus = document.getElementById("live-ws-status");
  const badge = document.getElementById("nav-live-badge");

  if (connected) {
    chip.hidden = false;
    chip.classList.add("connected");
    dot.classList.remove("fail");
    text.textContent = "Conectado";
    btnConnect.disabled = true;
    btnConnect.classList.add("is-disabled");
    btnDisconnect.disabled = false;
    btnDisconnect.classList.remove("is-disabled");
    venueSelect.disabled = true;
    modeSelect.disabled = true;
    kpiConnected.textContent = "Sí";
    if (wsStatus) wsStatus.hidden = false;
    if (badge) {
      badge.textContent = "LIVE";
      badge.classList.add("live-badge");
    }
    // Start polling
    if (!liveState.pollTimer) {
      liveState.pollTimer = setInterval(liveRefreshAll, 3000);
    }
    // Connect WebSocket
    liveConnectWs();
  } else {
    chip.hidden = true;
    chip.classList.remove("connected");
    dot.classList.add("fail");
    text.textContent = "Desconectado";
    btnConnect.disabled = false;
    btnConnect.classList.remove("is-disabled");
    btnDisconnect.disabled = true;
    btnDisconnect.classList.add("is-disabled");
    venueSelect.disabled = false;
    modeSelect.disabled = false;
    kpiConnected.textContent = "No";
    kpiVenue.textContent = "—";
    kpiMode.textContent = "—";
    kpiCapital.textContent = "—";
    kpiCurrency.textContent = "—";
    if (wsStatus) wsStatus.hidden = true;
    if (badge) {
      badge.textContent = "OFF";
      badge.classList.remove("live-badge");
    }
    // Stop polling
    if (liveState.pollTimer) {
      clearInterval(liveState.pollTimer);
      liveState.pollTimer = null;
    }
    // Disconnect WebSocket
    liveDisconnectWs();
  }
}

function updateLiveStatusUI(data) {
  if (!data) return;
  const modePill = document.getElementById("live-mode-pill");
  const kpiVenue = document.getElementById("live-kpi-venue");
  const kpiMode = document.getElementById("live-kpi-mode");
  const kpiCapital = document.getElementById("live-kpi-capital");
  const kpiCurrency = document.getElementById("live-kpi-currency");
  const kpiConnected = document.getElementById("live-kpi-connected");
  const badge = document.getElementById("nav-live-badge");

  kpiConnected.textContent = data.connected ? "Sí" : "No";
  kpiVenue.textContent = data.venue || "—";
  kpiMode.textContent = (data.mode || "—").toUpperCase();
  kpiCapital.textContent = data.initial_capital !== null && data.initial_capital !== undefined
    ? new Intl.NumberFormat("es-ES", { style: "currency", currency: data.base_currency || "USD" }).format(data.initial_capital)
    : "—";
  kpiCurrency.textContent = data.base_currency || "—";

  if (modePill) {
    modePill.textContent = (data.mode || "—").toUpperCase();
    modePill.className = "mode-pill";
    if (data.mode === "live") modePill.classList.add("live-mode-live");
    else if (data.mode === "paper") modePill.classList.add("live-mode-paper");
  }
  if (badge) {
    badge.textContent = data.connected ? "LIVE" : "OFF";
    if (data.connected) badge.classList.add("live-badge");
    else badge.classList.remove("live-badge");
  }

  liveSetConnected(!!data.connected);
}

function renderLiveAccount(account) {
  const wrap = document.getElementById("live-account-wrap");
  if (!wrap) return;

  if (!account || Object.keys(account).length === 0) {
    wrap.innerHTML = `<div class="live-empty">Sin datos de cuenta disponibles.</div>`;
    return;
  }

  const rows = [];
  const addRow = (label, value, cls) => {
    const v = value !== null && value !== undefined ? new Intl.NumberFormat("es-ES", { style: "currency", currency: account.currency || "USD" }).format(value) : "—";
    rows.push(`<div class="live-account-row"><span class="label">${escapeHtml(label)}</span><span class="value ${cls || ""}">${escapeHtml(v)}</span></div>`);
  };
  addRow("Cash", account.cash, null);
  addRow("Equity", account.equity, null);
  addRow("Buying power", account.buying_power, null);
  addRow("ID de cuenta", account.account_id, null);
  addRow("Moneda", account.currency, null);

  wrap.innerHTML = rows.join("");
}

function renderLivePositions(positions) {
  const tbody = document.getElementById("live-positions-tbody");
  const empty = document.getElementById("live-positions-empty");
  const kpiUnrealized = document.getElementById("live-kpi-unrealized");
  const kpiUnrealizedSub = document.getElementById("live-kpi-unrealized-sub");

  if (!positions || positions.length === 0) {
    tbody.innerHTML = "";
    empty.hidden = false;
    if (kpiUnrealized) { kpiUnrealized.textContent = "—"; kpiUnrealizedSub.textContent = "Sin posiciones"; }
    return;
  }
  empty.hidden = true;

  let totalUnrealized = 0;
  let html = "";
  positions.forEach((p) => {
    const pnl = Number(p.unrealized_pnl || 0);
    totalUnrealized += pnl;
    const pnlCls = pnl >= 0 ? "pos" : "neg";
    const sideCls = p.side === "long" ? "pos" : "neg";
    html += `
      <tr>
        <td><span class="mono">${escapeHtml(p.symbol)}</span></td>
        <td><span class="mono ${sideCls}">${escapeHtml(p.side)}</span></td>
        <td class="num"><span class="mono">${fmtNum(p.quantity, 4)}</span></td>
        <td class="num"><span class="mono">${fmtMoney(p.entry_price)}</span></td>
        <td class="num"><span class="mono">${fmtMoney(p.current_price)}</span></td>
        <td class="num"><span class="value ${pnlCls}">${fmtSignedMoney(pnl)}</span></td>
      </tr>
    `;
  });
  tbody.innerHTML = html;

  if (kpiUnrealized) {
    kpiUnrealized.textContent = fmtSignedMoney(totalUnrealized);
    kpiUnrealized.className = totalUnrealized >= 0 ? "kpi-val mono pos" : "kpi-val mono neg";
    kpiUnrealizedSub.textContent = totalUnrealized >= 0 ? "No realizado" : "No realizado";
  }
}

function renderLiveOrders(orders) {
  const tbody = document.getElementById("live-orders-tbody");
  const empty = document.getElementById("live-orders-empty");

  if (!orders || orders.length === 0) {
    tbody.innerHTML = "";
    empty.hidden = false;
    return;
  }
  empty.hidden = true;

  let html = "";
  orders.forEach((o) => {
    const statusCls = o.status && String(o.status).toLowerCase().includes("fill") ? "pos" : (o.status && String(o.status).toLowerCase().includes("reject") ? "fail" : "warn");
    html += `
      <tr>
        <td><span class="mono">${escapeHtml(o.order_id)}</span></td>
        <td><span class="mono">${escapeHtml(o.symbol)}</span></td>
        <td><span class="mono">${escapeHtml(o.side)}</span></td>
        <td class="num"><span class="mono">${fmtNum(o.quantity, 4)}</span></td>
        <td class="num"><span class="mono">${o.price !== null && o.price !== undefined ? fmtMoney(o.price) : "MKT"}</span></td>
        <td><span class="mono ${statusCls}">${escapeHtml(o.status)}</span></td>
        <td class="num">
          <button class="btn btn-ghost btn-xs" type="button" onclick="liveCancelOrder('${escapeHtml(o.order_id)}')" title="Cancelar orden">✕</button>
        </td>
      </tr>
    `;
  });
  tbody.innerHTML = html;
}

async function liveConnect() {
  const venueSelect = document.getElementById("live-venue-select");
  const modeSelect = document.getElementById("live-mode-select");
  const venue = venueSelect.value;
  const mode = modeSelect.value;

  const symbols = ["AAPL", "MSFT", "BTCUSD", "ETHUSD"];

  try {
    const res = await fetch(liveApiUrl("/connect"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ venue, venue_type: venue === "IBKR" ? "ibkr" : "sandbox", mode, symbols }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || "Error conectando al venue");
    }
    const data = await res.json();
    showToast(`Conectado a ${venue} (${mode})`);
    await liveRefreshAll();
    liveSetConnected(true);
  } catch (err) {
    showToast(`Error conectando: ${err.message}`, true);
  }
}

async function liveDisconnect() {
  try {
    const res = await fetch(liveApiUrl("/disconnect"), { method: "POST" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || "Error desconectando");
    }
    showToast("Desconectado del venue");
    liveSetConnected(false);
  } catch (err) {
    showToast(`Error desconectando: ${err.message}`, true);
  }
}

async function liveCancelOrder(orderId) {
  if (!confirm(`¿Cancelar orden ${orderId}?`)) return;
  try {
    const res = await fetch(liveApiUrl(`/cancel/${encodeURIComponent(orderId)}`), { method: "POST" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || "Error cancelando orden");
    }
    showToast("Orden cancelada");
    await liveFetchOrders();
  } catch (err) {
    showToast(`Error cancelando: ${err.message}`, true);
  }
}

function liveConnectWs() {
  liveDisconnectWs();
  const url = liveWsUrl();
  try {
    const ws = new WebSocket(url);
    liveState.ws = ws;
    liveState.wsUrl = url;

    ws.onopen = () => {
      const wsStatus = document.getElementById("live-ws-status");
      if (wsStatus) { wsStatus.hidden = false; wsStatus.querySelector(".ws-text").textContent = "WebSocket: conectado"; }
    };

    ws.onclose = () => {
      liveState.ws = null;
      const wsStatus = document.getElementById("live-ws-status");
      if (wsStatus) { wsStatus.hidden = false; wsStatus.querySelector(".ws-text").textContent = "WebSocket: desconectado"; wsStatus.style.background = "rgba(226,92,103,0.1)"; wsStatus.style.borderColor = "rgba(226,92,103,0.25)"; wsStatus.querySelector(".ws-text").style.color = "var(--fail)"; wsStatus.querySelector(".ws-dot").style.background = "var(--fail)"; }
      // Auto-reconnect after 3 seconds if still supposed to be connected
      if (liveState.connected) {
        clearTimeout(liveState.reconnectTimer);
        liveState.reconnectTimer = setTimeout(liveConnectWs, 3000);
      }
    };

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "status") {
          updateLiveStatusUI(msg);
        } else if (msg.type === "positions") {
          renderLivePositions(msg.positions);
          document.getElementById("live-kpi-positions").textContent = msg.positions.length;
        }
      } catch (e) {
        console.error("Error parsing WS message:", e);
      }
    };

    ws.onerror = (err) => {
      console.error("WebSocket error:", err);
    };
  } catch (err) {
    console.error("Error creating WebSocket:", err);
  }
}

function liveDisconnectWs() {
  if (liveState.ws) {
    try { liveState.ws.close(); } catch (e) {}
    liveState.ws = null;
  }
  clearTimeout(liveState.reconnectTimer);
  liveState.reconnectTimer = null;
}

function wireLiveEvents() {
  const btnConnect = document.getElementById("btn-live-connect");
  const btnDisconnect = document.getElementById("btn-live-disconnect");
  if (btnConnect) btnConnect.addEventListener("click", liveConnect);
  if (btnDisconnect) btnDisconnect.addEventListener("click", liveDisconnect);
}

function switchToLiveView() {
  switchView("live");
  liveRefreshAll();
}

// Expose cancel for inline HTML handlers
window.liveCancelOrder = liveCancelOrder;
