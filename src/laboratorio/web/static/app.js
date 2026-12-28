const state = {
  overview: null,
  selectedExpId: null,
  selectedExpData: null,
  chartMode: "equity",
  chartCategory: "all",
  activeSubtab: "summary",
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

const fmtPct = (v, digits = 2) =>
  v === null || v === undefined || Number.isNaN(Number(v))
    ? "—"
    : `${(Number(v) * 100).toFixed(digits)}%`;
const fmtNum = (v, digits = 2) =>
  v === null || v === undefined || Number.isNaN(Number(v)) ? "—" : Number(v).toFixed(digits);
const fmtMoney = (v) =>
  v === null || v === undefined || Number.isNaN(Number(v))
    ? "—"
    : Number(v).toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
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

function renderKV(containerId, rows) {
  const el = document.getElementById(containerId);
  el.innerHTML = rows
    .map(
      ([label, value]) =>
        `<div class="kv-row"><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`
    )
    .join("");
}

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
      <text x="${PAD_L - 8}" y="${PAD_T + 8}" text-anchor="end" fill="#708096" font-size="10" font-family="monospace">${fmtAxis(maxVal)}</text>
      <text x="${PAD_L - 8}" y="${PAD_T + H_EQ}" text-anchor="end" fill="#708096" font-size="10" font-family="monospace">${fmtAxis(minVal)}</text>
      <path d="${eqArea}" fill="url(#eqGrad)" />
      ${hasBm ? `<path d="${bmLine}" fill="none" stroke="#94a3b8" stroke-width="1.35" stroke-dasharray="5,4" opacity="0.82" />` : ""}
      <path d="${eqLine}" fill="none" stroke="#4f9cf9" stroke-width="1.85" />

      <line x1="${PAD_L}" y1="${yDdTop}" x2="${W - PAD_R}" y2="${yDdTop}" stroke="rgba(255,255,255,0.08)" />
      <text x="${PAD_L - 8}" y="${yDdTop + 8}" text-anchor="end" fill="#708096" font-size="10" font-family="monospace">0%</text>
      <text x="${PAD_L - 8}" y="${yDdTop + H_DD}" text-anchor="end" fill="#708096" font-size="10" font-family="monospace">${minDd.toFixed(0)}%</text>
      <path d="${ddArea}" fill="rgba(226,92,103,0.22)" />
      <path d="${ddLine}" fill="none" stroke="#e25c67" stroke-width="1.15" />

      <text x="${PAD_L}" y="${H - 4}" fill="#708096" font-size="10" font-family="monospace">${series[0].t}</text>
      <text x="${W - PAD_R}" y="${H - 4}" text-anchor="end" fill="#708096" font-size="10" font-family="monospace">${last.t}</text>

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
          <th>YTD</th>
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

function renderSideBreakdown(bd) {
  const wrap = document.getElementById("side-breakdown-wrap");
  const all = bd?.all || {};
  const lng = bd?.long || {};
  const sht = bd?.short || {};

  const rows = [
    ["Operaciones cerradas", all.n_trades ?? 0, lng.n_trades ?? 0, sht.n_trades ?? 0, false],
    ["Win Rate", fmtPct(all.win_rate, 1), fmtPct(lng.win_rate, 1), fmtPct(sht.win_rate, 1), false],
    ["PnL neto", fmtMoney(all.net_pnl), fmtMoney(lng.net_pnl), fmtMoney(sht.net_pnl), true, [all.net_pnl, lng.net_pnl, sht.net_pnl]],
    ["Ganancia bruta", fmtMoney(all.gross_profit), fmtMoney(lng.gross_profit), fmtMoney(sht.gross_profit), false],
    ["Pérdida bruta", fmtMoney(all.gross_loss), fmtMoney(lng.gross_loss), fmtMoney(sht.gross_loss), false],
    ["Profit Factor", fmtNum(all.profit_factor, 2), fmtNum(lng.profit_factor, 2), fmtNum(sht.profit_factor, 2), false],
    ["Trade medio", fmtMoney(all.avg_trade), fmtMoney(lng.avg_trade), fmtMoney(sht.avg_trade), true, [all.avg_trade, lng.avg_trade, sht.avg_trade]],
    ["Ganancia media / Pérdida media", `${fmtMoney(all.avg_win)} / ${fmtMoney(all.avg_loss)}`, `${fmtMoney(lng.avg_win)} / ${fmtMoney(lng.avg_loss)}`, `${fmtMoney(sht.avg_win)} / ${fmtMoney(sht.avg_loss)}`, false],
    ["Barras medias en trade", fmtNum(all.avg_bars, 1), fmtNum(lng.avg_bars, 1), fmtNum(sht.avg_bars, 1), false],
    ["Costes totales (Com+Slip+Spr+Fin)", fmtMoney(all.total_costs), fmtMoney(lng.total_costs), fmtMoney(sht.total_costs), false],
  ];

  wrap.innerHTML = `
    <table class="data-table">
      <thead>
        <tr>
          <th>Métrica</th>
          <th class="num">Total</th>
          <th class="num">Long</th>
          <th class="num">Short</th>
        </tr>
      </thead>
      <tbody>
        ${rows
          .map(([lbl, va, vl, vs, colorize, raw]) => {
            const cls = (idx) => {
              if (!colorize || !raw || raw[idx] == null) return "";
              return raw[idx] > 0 ? "pos" : raw[idx] < 0 ? "neg" : "";
            };
            return `<tr class="${colorize ? "row-highlight" : ""}">
              <td>${escapeHtml(lbl)}</td>
              <td class="num ${cls(0)}">${escapeHtml(va)}</td>
              <td class="num ${cls(1)}">${escapeHtml(vl)}</td>
              <td class="num ${cls(2)}">${escapeHtml(vs)}</td>
            </tr>`;
          })
          .join("")}
      </tbody>
    </table>`;
}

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

  const data = await apiGet(`/api/experiments/${encodeURIComponent(expId)}`);
  state.selectedExpData = data;
  document.getElementById("report-empty").hidden = true;
  document.getElementById("report-content").hidden = false;

  const { config, manifest, metrics, validation, charts, equity_series, monthly_returns, side_breakdown, trades_count } = data;
  const verdict = manifest.verdict || "FAIL";
  const vClass = verdict === "PASS" ? "pass" : "fail";

  document.getElementById("rep-eyebrow").textContent =
    `TRIAL #${manifest.trial_id ?? "?"} · N_TRIALS=${manifest.n_trials_strategy ?? "?"} · FASE ${(manifest.phase || "dev").toUpperCase()}`;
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
  const costs = metrics.costs_and_structure || {};
  const bm = metrics.benchmark || {};

  // KPI Strip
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
  document.getElementById("subtab-trades-count").textContent = `${trades_count}`;

  document.getElementById("rep-gates").innerHTML = checkEntries
    .map(
      ([k, ok]) =>
        `<span class="gate-pill ${ok ? "pass" : "fail"}">${ok ? "✓" : "✕"} ${escapeHtml(GATE_LABELS[k] || k)}</span>`
    )
    .join("");

  document.getElementById("survivorship-banner").hidden = !manifest.survivorship_warning;

  renderInteractiveEquityChart(equity_series);
  renderMonthlyHeatmap(monthly_returns);
  renderSideBreakdown(side_breakdown);

  renderKV("kv-risk", [
    ["Volatilidad anual", fmtPct(risk.volatility_annual, 2)],
    ["Sortino", fmtNum(ra.sortino, 2)],
    ["Calmar", fmtNum(ra.calmar, 2)],
    ["Omega", fmtNum(ra.omega, 2)],
    ["PSR (P[Sharpe > 0])", fmtPct(ra.psr, 1)],
    ["Min. Track Record", ra.min_track_record_length_bars != null ? `${fmtNum(ra.min_track_record_length_bars, 0)} barras` : "—"],
    ["VaR 95% / 99%", `${fmtPct(risk.var_95, 2)} / ${fmtPct(risk.var_99, 2)}`],
    ["CVaR 95%", fmtPct(risk.cvar_95, 2)],
    ["Skew / Kurtosis", `${fmtNum(dist.skewness, 2)} / ${fmtNum(dist.kurtosis, 2)}`],
    ["Exposición media", fmtPct(costs.avg_exposure_pct, 1)],
  ]);

  renderKV("kv-benchmark", [
    ["Alpha anual", fmtPct(bm.alpha_annual, 2)],
    ["Alpha p-valor (OLS)", fmtNum(bm.alpha_pvalue, 3)],
    ["Alpha p-valor (HAC)", fmtNum(bm.alpha_hac_pvalue, 3)],
    ["Beta", fmtNum(bm.beta, 2)],
    ["Beta p-valor (HAC)", fmtNum(bm.beta_hac_pvalue, 3)],
    ["R²", fmtNum(bm.r_squared, 3)],
    ["Information Ratio", fmtNum(bm.information_ratio, 2)],
    ["HAC lags / Barras", `${bm.hac_maxlags ?? "—"} / ${bm.aligned_bars ?? "—"}`],
    ["Buy & Hold benchmark", fmtPct(bm.benchmark_total_return, 2)],
    ["Turnover", `${fmtNum(costs.turnover, 2)}x`],
    ["Costes (Com+Slip+Spr)", fmtMoney((costs.total_commission || 0) + (costs.total_slippage || 0) + (costs.total_spread || 0))],
  ]);

  renderValidationCards(validation, manifest, config);
  renderChartGallery();
  renderTradesTable();
}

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

async function generateSyntheticDatasets(e) {
  e.preventDefault();
  const btn = document.getElementById("btn-generate-synthetic");
  const status = document.getElementById("synthetic-status");
  const symbols = document
    .getElementById("g-symbols")
    .value.split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  if (!symbols.length) {
    showToast("Indica al menos un símbolo.", true);
    return;
  }
  btn.disabled = true;
  status.hidden = false;
  status.className = "run-status mono";
  status.textContent = "Generando y validando Parquet sintético…";
  try {
    const res = await fetch("/api/synthetic/materialize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        symbols,
        market_profile: document.getElementById("g-market").value,
        preset: document.getElementById("g-preset").value,
        n_bars: Number(document.getElementById("g-bars").value),
        seed: Number(document.getElementById("g-seed").value),
        correlation: Number(document.getElementById("g-corr").value),
        overwrite: true,
      }),
    });
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || "No se pudieron generar los datasets");
    const syms = body.datasets.map((d) => `${d.symbol} (${d.row_count})`).join(", ");
    status.className = "run-status mono ok";
    status.textContent = `OK ${body.preset}: ${syms}`;
    showToast(`Datasets sintéticos guardados: ${syms}`);
    await refreshOverview(state.selectedExpId);
  } catch (err) {
    status.className = "run-status mono error";
    status.textContent = err.message;
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
  }
}

async function refreshOverview(selectExpId = null) {
  const ov = await apiGet("/api/overview");
  state.overview = ov;

  document.getElementById("nav-trials-count").textContent = ov.n_trials_total;
  document.getElementById("rail-summary").textContent = `${ov.pass_count} PASS · ${ov.fail_count} FAIL`;

  // Market & strategy selects (preservar seleccion previa si existe)
  const fMkt = document.getElementById("f-market");
  const uMkt = document.getElementById("u-market");
  const prevFMkt = fMkt.value;
  const prevUMkt = uMkt.value;
  const mktNames = ov.markets.map((m) => m.name);
  const fallbackMkt = mktNames.includes("cripto") ? "cripto" : mktNames[0] || "";
  const mOpts = ov.markets
    .map((m) => `<option value="${escapeHtml(m.name)}">${escapeHtml(m.name)} (${m.periods_per_year}/año)</option>`)
    .join("");
  fMkt.innerHTML = mOpts;
  fMkt.value = mktNames.includes(prevFMkt) ? prevFMkt : fallbackMkt;
  uMkt.innerHTML = mOpts;
  uMkt.value = mktNames.includes(prevUMkt) ? prevUMkt : fallbackMkt;
  const gMkt = document.getElementById("g-market");
  if (gMkt) {
    const prevGMkt = gMkt.value;
    gMkt.innerHTML = mOpts;
    gMkt.value = mktNames.includes(prevGMkt) ? prevGMkt : fallbackMkt;
  }
  fillPresetSelects(ov.synthetic_presets || []);
  renderLocalDatasetChips();

  const stratSel = document.getElementById("f-strategy");
  const prevStrat = stratSel.value;
  stratSel.innerHTML = ov.strategies
    .map((s) => {
      const lbl = ov.strategy_schemas?.[s]?.label || s;
      return `<option value="${escapeHtml(s)}">${escapeHtml(lbl)}</option>`;
    })
    .join("");
  stratSel.value = ov.strategies.includes(prevStrat) ? prevStrat : ov.strategies[0];
  renderStrategyParams(stratSel.value);

  // Registry strategy filter
  const regStrat = document.getElementById("reg-strategy");
  const prevRegStrat = regStrat.value;
  regStrat.innerHTML = `<option value="all">Estrategia: Todas</option>` +
    ov.strategies.map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");
  regStrat.value = ov.strategies.includes(prevRegStrat) ? prevRegStrat : "all";

  // Experiment selector
  const expSel = document.getElementById("exp-selector");
  expSel.innerHTML = ov.runs
    .map(
      (r) =>
        `<option value="${escapeHtml(r.exp_id)}">#${r.trial_id} · ${escapeHtml(r.verdict)} · ${escapeHtml(r.experiment_name)}</option>`
    )
    .join("");

  // Recent runs rail
  const recent = document.getElementById("recent-runs");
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

  // Datasets table
  const dsBody = document.getElementById("datasets-tbody");
  dsBody.innerHTML = ov.datasets.length
    ? ov.datasets
        .map(
          (d) => `
        <tr>
          <td class="mono" style="color:var(--ink-1)">${escapeHtml(d.symbol)}</td>
          <td>${escapeHtml(d.market)}</td>
          <td class="num">${d.row_count}</td>
          <td class="mono">${escapeHtml(String(d.start_utc).slice(0, 10))} → ${escapeHtml(String(d.end_utc).slice(0, 10))}</td>
          <td class="num">${d.duplicates_removed}</td>
          <td class="num">${d.missing_gaps_detected}</td>
          <td class="num">${d.outliers_flagged}</td>
          <td class="mono">${escapeHtml(String(d.sha256).slice(0, 12))}…</td>
          <td class="num">${d.size_kb} KB</td>
          <td>
            <div class="row-actions">
              <button type="button" class="btn btn-ghost btn-xs ds-preview" data-symbol="${escapeHtml(d.symbol)}">Ver</button>
              <button type="button" class="btn btn-ghost btn-xs ds-delete" data-symbol="${escapeHtml(d.symbol)}" style="color:var(--fail)">Borrar</button>
            </div>
          </td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="10" style="text-align:center;color:var(--ink-3);padding:20px">Todavía no has ingestado archivos reales. Sube un CSV, XLSX o Parquet arriba.</td></tr>`;

  dsBody.querySelectorAll(".ds-preview").forEach((b) => {
    b.addEventListener("click", () => openDatasetPreview(b.dataset.symbol));
  });
  dsBody.querySelectorAll(".ds-delete").forEach((b) => {
    b.addEventListener("click", () => deleteDataset(b.dataset.symbol));
  });

  // Compare selectors
  const cmpOpts = ov.runs
    .map(
      (r) =>
        `<option value="${escapeHtml(r.exp_id)}">#${r.trial_id} · ${escapeHtml(r.verdict)} · ${escapeHtml(r.experiment_name)} (${escapeHtml(r.strategy_name)})</option>`
    )
    .join("");
  document.getElementById("cmp-a").innerHTML = cmpOpts;
  document.getElementById("cmp-b").innerHTML = cmpOpts;
  if (ov.runs.length > 1) {
    document.getElementById("cmp-b").value = ov.runs[1].exp_id;
  }

  renderRegistryTable();
  const targetId = selectExpId || state.selectedExpId || (ov.runs[0] && ov.runs[0].exp_id) || null;
  await loadExperiment(targetId);
  checkHoldoutStatus();
}

function closePreview() {
  document.getElementById("preview-modal").hidden = true;
}

async function openDatasetPreview(symbol) {
  try {
    const data = await apiGet(`/api/data/${encodeURIComponent(symbol)}/preview`);
    document.getElementById("preview-title").textContent =
      `${data.symbol} · ${data.row_count} barras (primeras 5 y últimas 5 UTC)`;
    const renderRows = (rows) =>
      rows
        .map(
          (r) => `<tr>
            <td class="mono">${escapeHtml(r.timestamp)}</td>
            <td class="num">${fmtNum(r.open, 4)}</td>
            <td class="num">${fmtNum(r.high, 4)}</td>
            <td class="num">${fmtNum(r.low, 4)}</td>
            <td class="num">${fmtNum(r.close, 4)}</td>
            <td class="num">${fmtNum(r.volume, 2)}</td>
          </tr>`
        )
        .join("");
    document.getElementById("preview-body").innerHTML = `
      <table class="data-table">
        <thead><tr><th>Timestamp UTC</th><th class="num">Open</th><th class="num">High</th><th class="num">Low</th><th class="num">Close</th><th class="num">Volume</th></tr></thead>
        <tbody>
          ${renderRows(data.head)}
          <tr><td colspan="6" style="text-align:center;color:var(--ink-3)">…</td></tr>
          ${renderRows(data.tail)}
        </tbody>
      </table>`;
    document.getElementById("preview-modal").hidden = false;
  } catch (err) {
    showToast(err.message, true);
  }
}

async function deleteDataset(symbol) {
  if (!confirm(`¿Borrar el dataset procesado "${symbol}"? (El archivo en datos/crudo no se elimina.)`)) return;
  try {
    const res = await fetch(`/api/data/${encodeURIComponent(symbol)}`, { method: "DELETE" });
    if (!res.ok) {
      const body = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(body.detail);
    }
    showToast(`Dataset ${symbol} eliminado.`);
    await refreshOverview();
  } catch (err) {
    showToast(err.message, true);
  }
}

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

  document.getElementById("btn-go-run").addEventListener("click", () => switchView("run"));
  document.getElementById("btn-empty-demo").addEventListener("click", () => switchView("run"));
  document.getElementById("btn-clone-exp").addEventListener("click", cloneCurrentExperiment);
  document.getElementById("exp-selector").addEventListener("change", (e) => loadExperiment(e.target.value));
  document.getElementById("f-strategy").addEventListener("change", (e) => renderStrategyParams(e.target.value));
  document.getElementById("btn-compare").addEventListener("click", runCompare);
  document.getElementById("f-preset").addEventListener("change", updatePresetHints);
  document.getElementById("g-preset").addEventListener("change", updatePresetHints);
  document.getElementById("btn-preview-synthetic").addEventListener("click", previewSynthetic);
  document.getElementById("synthetic-form").addEventListener("submit", generateSyntheticDatasets);

  document.getElementById("f-name").addEventListener("input", () => {
    clearTimeout(holdoutTimer);
    holdoutTimer = setTimeout(checkHoldoutStatus, 250);
  });

  // Live filters
  ["tr-search", "tr-side", "tr-reason"].forEach((id) => {
    document.getElementById(id).addEventListener("input", renderTradesTable);
    document.getElementById(id).addEventListener("change", renderTradesTable);
  });
  ["reg-search", "reg-verdict", "reg-strategy"].forEach((id) => {
    document.getElementById(id).addEventListener("input", renderRegistryTable);
    document.getElementById(id).addEventListener("change", renderRegistryTable);
  });

  // Lightbox & Preview modal
  document.getElementById("lightbox-close").addEventListener("click", closeLightbox);
  document.getElementById("lightbox-btn-close").addEventListener("click", closeLightbox);
  document.getElementById("preview-close").addEventListener("click", closePreview);
  document.getElementById("preview-btn-close").addEventListener("click", closePreview);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!document.getElementById("lightbox").hidden) closeLightbox();
      if (!document.getElementById("preview-modal").hidden) closePreview();
    }
  });

  // Mode toggle in Run view
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => setRunMode(btn.dataset.mode));
  });

  // Run experiment form
  document.getElementById("run-form").addEventListener("submit", async (e) => {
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
  });

  // Upload CSV / XLSX / Parquet
  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("u-file");
  const dropLabel = document.getElementById("drop-label");
  const setFileLabel = (file) => {
    if (!file) return;
    dropLabel.textContent = `Archivo seleccionado: ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
    if (!document.getElementById("u-symbol").value.trim()) {
      document.getElementById("u-symbol").value = file.name.replace(/\.[^.]+$/, "").toUpperCase();
    }
  };
  fileInput.addEventListener("change", () => setFileLabel(fileInput.files[0]));
  ["dragenter", "dragover"].forEach((ev) =>
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    })
  );
  ["dragleave", "drop"].forEach((ev) =>
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
    })
  );
  dropzone.addEventListener("drop", (e) => {
    if (e.dataTransfer.files?.length) {
      fileInput.files = e.dataTransfer.files;
      setFileLabel(e.dataTransfer.files[0]);
    }
  });

  document.getElementById("upload-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = fileInput.files[0];
    if (!file) {
      showToast("Selecciona un archivo primero.", true);
      return;
    }
    const btn = document.getElementById("btn-upload");
    const status = document.getElementById("upload-status");
    btn.disabled = true;
    status.hidden = false;
    status.className = "run-status mono";
    status.textContent = "Validando integridad OHLCV y guardando Parquet…";

    const fd = new FormData();
    fd.append("file", file);
    fd.append("symbol", document.getElementById("u-symbol").value.trim());
    fd.append("market", document.getElementById("u-market").value);
    fd.append("source_timezone", document.getElementById("u-tz").value.trim() || "UTC");
    fd.append("splits_dividends_adjusted", document.getElementById("u-adj").checked ? "true" : "false");

    const colMap = {};
    for (const target of ["timestamp", "open", "high", "low", "close", "volume"]) {
      const val = document.getElementById(`cm-${target}`).value.trim();
      if (val) colMap[val] = target;
    }
    if (Object.keys(colMap).length > 0) {
      fd.append("column_map_json", JSON.stringify(colMap));
    }

    try {
      const res = await fetch("/api/data/upload", { method: "POST", body: fd });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || "Error al ingestar archivo");
      const m = body.metadata;
      status.className = "run-status mono ok";
      status.textContent = `OK ${m.symbol}: ${m.row_count} barras · SHA ${m.sha256.slice(0, 12)}…`;
      showToast(`Datos de ${m.symbol} ingestados correctamente.`);
      await refreshOverview();
    } catch (err) {
      status.className = "run-status mono error";
      status.textContent = err.message;
      showToast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });
}

(async function init() {
  wireEvents();
  try {
    await refreshOverview();
  } catch (err) {
    showToast(`No se pudo conectar con la API local: ${err.message}`, true);
  }
})();
