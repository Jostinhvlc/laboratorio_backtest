"""Graficos del laboratorio (core + Monte Carlo, GMM y diagnostico) y guardado autocontenido."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from laboratorio.ingesta.loader import align_series_calendar
from laboratorio.schemas import BacktestResult, ExperimentConfig

sns.set_theme(style="darkgrid", context="notebook")

# Paleta oscura alineada con src/laboratorio/web/static/styles.css
DARK_FIG = "#0d1014"
DARK_AX = "#0a0d11"
DARK_GRID = "#1e2530"
DARK_SPINE = "#283140"
DARK_TEXT = "#edf1f7"
DARK_MUTED = "#9aa7ba"
COL_SIGNAL = "#5ea0f7"
COL_SIGNAL_SOFT = "#3d6faa"
COL_PASS = "#3fb984"
COL_FAIL = "#e05d67"
COL_WARN = "#d8a24a"
COL_NEUTRAL = "#707d91"

plt.rcParams.update(
    {
        "figure.facecolor": DARK_FIG,
        "savefig.facecolor": DARK_FIG,
        "savefig.edgecolor": DARK_FIG,
        "axes.facecolor": DARK_AX,
        "axes.edgecolor": DARK_SPINE,
        "axes.labelcolor": DARK_MUTED,
        "axes.titlecolor": DARK_TEXT,
        "axes.titlesize": 12,
        "axes.titleweight": "semibold",
        "axes.titlepad": 10,
        "axes.grid": True,
        "grid.color": DARK_GRID,
        "grid.linewidth": 0.7,
        "grid.alpha": 0.9,
        "xtick.color": DARK_MUTED,
        "ytick.color": DARK_MUTED,
        "text.color": DARK_TEXT,
        "legend.facecolor": "#13171e",
        "legend.edgecolor": DARK_SPINE,
        "legend.labelcolor": DARK_TEXT,
        "legend.framealpha": 0.92,
    }
)


def _style_colorbar(cbar: Any) -> None:
    cbar.ax.yaxis.set_tick_params(color=DARK_MUTED)
    cbar.outline.set_edgecolor(DARK_SPINE)
    cbar.set_label(cbar.ax.get_ylabel(), color=DARK_MUTED)
    plt.setp(cbar.ax.get_yticklabels(), color=DARK_MUTED)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, np.ndarray):
        return f"<ndarray shape={obj.shape}>"
    if isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    return str(obj)


def generate_all_charts(
    result: BacktestResult,
    metrics: dict[str, Any],
    validation: dict[str, Any],
    output_dir: str | Path,
    *,
    benchmark_returns: pd.Series | None = None,
) -> dict[str, Path]:
    """Genera los 7 graficos core + heatmap/Monte Carlo en PNG."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    generated: dict[str, Path] = {}

    eq = result.equity_curve
    rets = eq["returns"]

    # 1. Equity curve con drawdown marcado
    p1 = out / "01_equity_drawdown.png"
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(11, 6.5), sharex=True, gridspec_kw={"height_ratios": [2.2, 1]}
    )
    ax1.plot(eq.index, eq["equity"], color=COL_SIGNAL, lw=1.6, label="Estrategia (MtM)")
    ax1.axhline(result.initial_capital, color=COL_NEUTRAL, ls="--", lw=0.9, label="Capital inicial")
    ax1.set_title("Curva de Equity y Drawdown (Mark-to-Market)")
    ax1.set_ylabel("Equity")
    ax1.legend(loc="best")
    ax2.fill_between(eq.index, eq["drawdown"] * 100.0, 0.0, color=COL_FAIL, alpha=0.28)
    ax2.plot(eq.index, eq["drawdown"] * 100.0, color=COL_FAIL, lw=1.0)
    ax2.set_ylabel("Drawdown (%)")
    ax2.set_xlabel("Fecha (UTC)")
    fig.tight_layout()
    fig.savefig(p1, dpi=140)
    plt.close(fig)
    generated["equity_drawdown"] = p1

    # 2. Retornos acumulados estrategia vs benchmark
    if benchmark_returns is not None and len(benchmark_returns) > 1:
        s_ret, b_ret = align_series_calendar(rets, benchmark_returns, method="inner")
        if len(s_ret) > 1:
            p2 = out / "02_retornos_vs_benchmark.png"
            fig, ax = plt.subplots(figsize=(11, 4.8))
            ax.plot(
                s_ret.index,
                (1.0 + s_ret).cumprod() - 1.0,
                color=COL_SIGNAL,
                label="Estrategia",
                lw=1.6,
            )
            ax.plot(
                b_ret.index,
                (1.0 + b_ret).cumprod() - 1.0,
                color=DARK_MUTED,
                label="Benchmark (Buy & Hold)",
                lw=1.4,
                ls="--",
            )
            ax.set_title("Retorno Acumulado: Estrategia vs Benchmark")
            ax.set_ylabel("Retorno acumulado")
            ax.set_xlabel("Fecha (UTC)")
            ax.legend(loc="best")
            fig.tight_layout()
            fig.savefig(p2, dpi=140)
            plt.close(fig)
            generated["retornos_vs_benchmark"] = p2

            # 4. Dispersion estrategia vs benchmark (Beta / Alpha)
            p4 = out / "04_scatter_beta.png"
            bm = metrics.get("benchmark", {})
            fig, ax = plt.subplots(figsize=(7.5, 5.5))
            ax.scatter(b_ret * 100.0, s_ret * 100.0, alpha=0.42, s=15, color=COL_SIGNAL)
            if len(b_ret) > 2 and float(b_ret.std(ddof=1)) > 1e-12:
                xs = np.linspace(float(b_ret.min()), float(b_ret.max()), 100)
                beta = float(bm.get("beta", 0.0))
                alpha_ann = float(bm.get("alpha_annual", 0.0))
                ppy = float(metrics.get("performance", {}).get("periods_per_year", 252))
                ys = (alpha_ann / ppy) + beta * xs
                ax.plot(xs * 100.0, ys * 100.0, color=COL_FAIL, lw=1.8, label="Regresion OLS")
                ax.legend(loc="best")
            ax.set_title(
                f"Estrategia vs Benchmark | Beta={bm.get('beta', 0.0):.2f}, "
                f"Alpha={bm.get('alpha_annual', 0.0) * 100:.2f}% anual, "
                f"R2={bm.get('r_squared', 0.0):.2f}"
            )
            ax.set_xlabel("Retorno Benchmark (%)")
            ax.set_ylabel("Retorno Estrategia (%)")
            fig.tight_layout()
            fig.savefig(p4, dpi=140)
            plt.close(fig)
            generated["scatter_beta"] = p4

    # 3. Histograma de retornos con marca de VaR y CVaR
    p3 = out / "03_histograma_retornos_var.png"
    var_95 = metrics["risk"]["var_95"] * 100.0
    var_99 = metrics["risk"]["var_99"] * 100.0
    cvar_95 = metrics["risk"]["cvar_95"] * 100.0
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    sns.histplot(
        rets * 100.0,
        bins=50,
        kde=True,
        ax=ax,
        color=COL_SIGNAL,
        alpha=0.5,
        edgecolor=DARK_FIG,
        linewidth=0.5,
    )
    ax.axvline(var_95, color=COL_WARN, ls="--", lw=1.5, label=f"VaR 95%: {var_95:.2f}%")
    ax.axvline(var_99, color=COL_FAIL, ls="--", lw=1.5, label=f"VaR 99%: {var_99:.2f}%")
    ax.axvline(cvar_95, color="#b388eb", ls=":", lw=1.6, label=f"CVaR 95%: {cvar_95:.2f}%")
    ax.set_title("Distribucion de Retornos por Barra con VaR y CVaR")
    ax.set_xlabel("Retorno (%)")
    ax.set_ylabel("Frecuencia")
    ax.legend(loc="best")
    fig.tight_layout()
    fig.savefig(p3, dpi=140)
    plt.close(fig)
    generated["histograma_var"] = p3

    # 5. Barras walk-forward out-of-sample
    wf = validation.get("walk_forward", {})
    wf_windows = wf.get("windows", [])
    if wf_windows:
        p5 = out / "05_walk_forward_oos.png"
        labels = [f"W{w['window']}" for w in wf_windows]
        is_vals = [w["is_sharpe"] for w in wf_windows]
        oos_vals = [w["oos_sharpe"] for w in wf_windows]
        x = np.arange(len(labels))
        width = 0.36
        fig, ax = plt.subplots(figsize=(9.5, 4.8))
        ax.bar(x - width / 2, is_vals, width, label="In-Sample (IS)", color=COL_SIGNAL_SOFT)
        ax.bar(x + width / 2, oos_vals, width, label="Out-of-Sample (OOS)", color=COL_SIGNAL)
        ax.axhline(0.0, color=DARK_MUTED, lw=0.8)
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_title(
            f"Purged Walk-Forward | Ratio OOS/IS={wf.get('oos_is_ratio', 0.0):.2f} | "
            f"% Ventanas Positivas={wf.get('pct_positive_oos', 0.0):.0f}%"
        )
        ax.set_ylabel("Sharpe Ratio")
        ax.legend(loc="best")
        fig.tight_layout()
        fig.savefig(p5, dpi=140)
        plt.close(fig)
        generated["walk_forward_oos"] = p5

    # 6. Curvas de sensibilidad de parametros (+-10-20%)
    sens = validation.get("parameter_sensitivity", {})
    curves = sens.get("curves", {})
    if curves:
        p6 = out / "06_sensibilidad_parametros.png"
        fig, ax = plt.subplots(figsize=(9.5, 4.8))
        palette_sens = [COL_SIGNAL, COL_PASS, COL_WARN, "#b388eb", "#4fd1c5", "#f687b3"]
        for idx, (param_name, pts) in enumerate(curves.items()):
            if not pts:
                continue
            mults = [pt["multiplier"] * 100.0 - 100.0 for pt in pts]
            srs = [pt["sharpe"] for pt in pts]
            ax.plot(
                mults,
                srs,
                marker="o",
                lw=1.7,
                color=palette_sens[idx % len(palette_sens)],
                label=param_name,
            )
        ax.axvline(0.0, color=DARK_MUTED, ls="--", lw=0.8)
        ax.axhline(0.0, color=COL_NEUTRAL, ls=":", lw=0.8)
        ax.set_title(
            f"Sensibilidad de Parametros (±20%) | Meseta={sens.get('plateau_ratio', 0.0):.2f}"
        )
        ax.set_xlabel("Variacion respecto al valor base (%)")
        ax.set_ylabel("Sharpe Ratio")
        ax.legend(loc="best")
        fig.tight_layout()
        fig.savefig(p6, dpi=140)
        plt.close(fig)
        generated["sensibilidad_parametros"] = p6

    # 7. Comparativa estrategia real vs distribucion coin toss
    ct = validation.get("coin_toss", {})
    null_sharpes = ct.get("null_sharpes")
    if null_sharpes is not None and len(null_sharpes) > 0:
        p7 = out / "07_coin_toss_null_vs_real.png"
        real_sr = float(ct["real_sharpe"])
        p95 = float(ct["null_p95"])
        fig, ax = plt.subplots(figsize=(9.5, 4.8))
        sns.histplot(
            null_sharpes,
            bins=40,
            kde=True,
            color=COL_NEUTRAL,
            alpha=0.55,
            edgecolor=DARK_FIG,
            linewidth=0.5,
            ax=ax,
        )
        ax.axvline(p95, color=COL_WARN, ls="--", lw=1.6, label=f"Percentil 95 nulo: {p95:.2f}")
        ax.axvline(
            real_sr,
            color=COL_PASS if real_sr >= p95 else COL_FAIL,
            lw=2.2,
            label=f"Real: {real_sr:.2f} (p={ct['p_value']:.3f})",
        )
        ax.set_title(
            f"Prueba Nula Coin Toss (n={ct['n_simulations']}) | "
            f"Percentil={ct['percentile_rank']:.1f}%"
        )
        ax.set_xlabel("Sharpe Ratio")
        ax.set_ylabel("Frecuencia")
        ax.legend(loc="best")
        fig.tight_layout()
        fig.savefig(p7, dpi=140)
        plt.close(fig)
        generated["coin_toss"] = p7

    # 8. Distribucion Monte Carlo de Max Drawdown
    mc = validation.get("monte_carlo", {})
    mdd_dist = mc.get("mdd_distribution")
    if mdd_dist is not None and len(mdd_dist) > 0:
        p8 = out / "08_monte_carlo_mdd.png"
        fig, ax = plt.subplots(figsize=(9.5, 4.8))
        sns.histplot(
            mdd_dist * 100.0,
            bins=40,
            kde=True,
            color="#9d7e6f",
            alpha=0.55,
            edgecolor=DARK_FIG,
            linewidth=0.5,
            ax=ax,
        )
        ax.axvline(
            mc["observed_mdd"] * 100.0,
            color=COL_SIGNAL,
            lw=2.0,
            label=f"MDD observado: {mc['observed_mdd'] * 100:.1f}%",
        )
        ax.axvline(
            mc["mdd_p95"] * 100.0,
            color=COL_FAIL,
            ls="--",
            lw=1.8,
            label=f"MDD p95: {mc['mdd_p95'] * 100:.1f}%",
        )
        ax.set_title(
            f"Monte Carlo Secuencia (Block Bootstrap, n={mc['n_simulations']}) | "
            f"Prob. ruina={mc['prob_ruin'] * 100:.2f}%"
        )
        ax.set_xlabel("Max Drawdown (%)")
        ax.set_ylabel("Frecuencia")
        ax.legend(loc="best")
        fig.tight_layout()
        fig.savefig(p8, dpi=140)
        plt.close(fig)
        generated["monte_carlo_mdd"] = p8

    # 9. Heatmap 2D de sensibilidad (meseta vs pico aislado)
    hm = validation.get("heatmap_2d", {})
    z_raw = hm.get("z")
    if z_raw and len(z_raw) >= 2 and len(hm.get("x_values", [])) >= 2:
        p9 = out / "09_heatmap_sensibilidad.png"
        z_arr = np.array(
            [[np.nan if v is None else float(v) for v in row] for row in z_raw],
            dtype=float,
        )
        if np.isfinite(z_arr).any():
            fig, ax = plt.subplots(figsize=(7.6, 5.4))
            from matplotlib.colors import LinearSegmentedColormap

            dark_div = LinearSegmentedColormap.from_list(
                "dark_div", [COL_FAIL, "#1b222c", COL_PASS]
            )
            hm_plot = sns.heatmap(
                z_arr,
                annot=True,
                fmt=".2f",
                annot_kws={"color": DARK_TEXT, "fontsize": 9.5},
                cmap=dark_div,
                center=0.0,
                linewidths=0.8,
                linecolor=DARK_FIG,
                xticklabels=[f"{v:g}" for v in hm["x_values"]],
                yticklabels=[f"{v:g}" for v in hm["y_values"]],
                ax=ax,
                cbar_kws={"label": "Sharpe Ratio"},
            )
            if hm_plot.collections and hm_plot.collections[0].colorbar is not None:
                _style_colorbar(hm_plot.collections[0].colorbar)
            ax.set_xlabel(hm.get("param_x", "param_x"))
            ax.set_ylabel(hm.get("param_y", "param_y"))
            ax.set_title("Heatmap 2D de Sensibilidad (Meseta vs Pico)")
            fig.tight_layout()
            fig.savefig(p9, dpi=140)
            plt.close(fig)
            generated["heatmap_sensibilidad"] = p9

    # 10. Regimenes GMM (scikit-learn): Sharpe y peso de cada regimen
    gmm = validation.get("regimes_gmm", {})
    gmm_regimes = gmm.get("regimes", {}) if gmm.get("available") else {}
    if gmm_regimes:
        p10 = out / "10_regimenes_gmm.png"
        labels_g = list(gmm_regimes.keys())
        sharpes_g = [float(v.get("sharpe", 0.0)) for v in gmm_regimes.values()]
        shares_g = [float(v.get("share_pct", 0.0)) for v in gmm_regimes.values()]
        colors_g = [
            COL_PASS if s > 0 else COL_FAIL for s in sharpes_g
        ]
        fig, (axg1, axg2) = plt.subplots(1, 2, figsize=(11, 4.6))
        xg = np.arange(len(labels_g))
        axg1.bar(xg, sharpes_g, color=colors_g, width=0.6)
        axg1.axhline(0.0, color=DARK_MUTED, lw=0.8)
        axg1.set_xticks(xg)
        axg1.set_xticklabels(labels_g)
        axg1.set_ylabel("Sharpe Ratio")
        axg1.set_title(f"Sharpe por regimen GMM (k={gmm.get('n_components', 0):.0f})")
        axg2.bar(xg, shares_g, color=COL_SIGNAL, width=0.6)
        axg2.set_xticks(xg)
        axg2.set_xticklabels(labels_g)
        axg2.set_ylabel("% de barras")
        axg2.set_title("Peso temporal de cada regimen")
        fig.suptitle(
            f"Regimenes GMM causales | BIC={gmm.get('bic', 0.0):.1f} | "
            f"train={gmm.get('train_bars', 0.0):.0f} barras",
            color=DARK_TEXT,
        )
        fig.tight_layout()
        fig.savefig(p10, dpi=140)
        plt.close(fig)
        generated["regimenes_gmm"] = p10

    # 11. Diagnostico de calidad de datos (ADF, Ljung-Box, Jarque-Bera, outliers)
    quality = validation.get("data_quality", {})
    available_q = {
        sym: q for sym, q in quality.items() if isinstance(q, dict) and q.get("available")
    }
    if available_q:
        first_sym = next(iter(available_q))
        q = available_q[first_sym]
        p11 = out / "11_diagnostico_datos.png"
        test_names = ["ADF retornos", "ADF precio", "Ljung-Box", "Jarque-Bera"]
        pvals = [
            float(q.get("adf_returns_pvalue", 1.0)),
            float(q.get("adf_price_pvalue", 1.0)),
            float(q.get("ljung_box_pvalue", 1.0)),
            float(q.get("jarque_bera_pvalue", 1.0)),
        ]
        fig, (axd1, axd2) = plt.subplots(1, 2, figsize=(11, 4.4))
        yd = np.arange(len(test_names))
        bar_colors = [COL_PASS if pv < 0.05 else COL_NEUTRAL for pv in pvals]
        axd1.barh(yd, pvals, color=bar_colors, height=0.55)
        axd1.axvline(0.05, color=COL_WARN, ls="--", lw=1.4, label="alpha = 0.05")
        axd1.set_yticks(yd)
        axd1.set_yticklabels(test_names)
        axd1.set_xlim(0.0, 1.02)
        axd1.set_xlabel("p-value")
        for yi, pv in zip(yd, pvals, strict=False):
            # Evita que la etiqueta cruce la linea alpha=0.05 cuando el p-value es minimo
            text_x = max(pv, 0.05) + 0.02
            axd1.text(
                min(text_x, 0.90),
                yi,
                f"{pv:.3g}",
                va="center",
                color=DARK_TEXT,
                fontsize=9,
            )
        axd1.set_title("Contrastes estadisticos (verde: rechaza H0)")
        axd1.legend(loc="lower right")
        n_bars_q = int(q.get("n_obs", 0))
        out_share = float(q.get("outlier_share_pct", 0.0))
        labels_d = ["Normales", "Outliers IF"]
        vals_d = [max(0.0, 100.0 - out_share), out_share]
        axd2.bar(labels_d, vals_d, color=[COL_SIGNAL, COL_WARN], width=0.55)
        for xi, vi in enumerate(vals_d):
            axd2.text(xi, vi + 0.8, f"{vi:.1f}%", ha="center", color=DARK_TEXT, fontsize=9)
        axd2.set_ylim(0.0, 110.0)
        axd2.set_ylabel("% de observaciones")
        axd2.set_title(
            f"IsolationForest ({first_sym}) | n={n_bars_q} | "
            f"skew={q.get('skewness', 0.0):.2f} kurt={q.get('kurtosis_excess', 0.0):.2f}",
            fontsize=10.5,
        )
        fig.tight_layout()
        fig.savefig(p11, dpi=140)
        plt.close(fig)
        generated["diagnostico_datos"] = p11

    # 12. Perfil de metricas (tearsheet chart-first: ratios, captura, drawdowns, evidencia)
    perf = metrics.get("performance", {})
    risk = metrics.get("risk", {})
    ra = metrics.get("risk_adjusted", {})
    dist = metrics.get("distribution_and_trades", {})
    bench = metrics.get("benchmark", {})
    p12 = out / "12_perfil_metricas.png"
    fig = plt.figure(figsize=(12.5, 7.2))
    gs = fig.add_gridspec(2, 2, width_ratios=[1.15, 1.0], hspace=0.38, wspace=0.24)
    ax_ratio = fig.add_subplot(gs[0, 0])
    ax_cap = fig.add_subplot(gs[0, 1])
    ax_dd = fig.add_subplot(gs[1, 0])
    ax_ev = fig.add_subplot(gs[1, 1])

    def _num(value: Any) -> float | None:
        try:
            fv = float(value)
        except (TypeError, ValueError):
            return None
        return fv if np.isfinite(fv) else None

    ratio_rows = [
        (
            "Sharpe",
            _num(ra.get("sharpe")),
            _num(ra.get("sharpe_ci_95_low")),
            _num(ra.get("sharpe_ci_95_high")),
        ),
        (
            "Sortino",
            _num(ra.get("sortino")),
            _num(ra.get("sortino_ci_95_low")),
            _num(ra.get("sortino_ci_95_high")),
        ),
        ("Calmar", _num(ra.get("calmar")), None, None),
        ("Omega", _num(ra.get("omega")), None, None),
        ("Martin (UPI)", _num(ra.get("martin_ratio")), None, None),
        ("Sterling", _num(ra.get("sterling_ratio")), None, None),
        ("Recovery Factor", _num(ra.get("recovery_factor")), None, None),
        ("Gain / Pain", _num(dist.get("gain_to_pain_ratio")), None, None),
        ("Tail Ratio", _num(dist.get("tail_ratio")), None, None),
        ("SQN", _num(dist.get("sqn")), None, None),
    ]
    finite_vals = [v for _, v, _, _ in ratio_rows if v is not None]
    finite_vals += [v for _, _, lo, hi in ratio_rows for v in (lo, hi) if v is not None]
    ratio_rows_plot = [(lbl, v if v is not None else 0.0, lo, hi) for lbl, v, lo, hi in ratio_rows]
    y_pos = np.arange(len(ratio_rows_plot))
    max_abs = max([abs(v) for v in finite_vals] + [1.0]) * 1.18
    for yi, (_lbl, v, lo, hi) in zip(y_pos, ratio_rows_plot, strict=False):
        color = COL_PASS if v >= 0 else COL_FAIL
        if lo is not None and hi is not None:
            ax_ratio.plot(
                [lo, hi], [yi, yi], color=COL_SIGNAL, lw=2.2, alpha=0.55, solid_capstyle="round"
            )
        ax_ratio.plot([0, v], [yi, yi], color=color, lw=1.4, alpha=0.75)
        ax_ratio.scatter(
            [v], [yi], color=color, s=42, zorder=3, edgecolors=DARK_FIG, linewidths=0.8
        )
        label_txt = "N/D" if ratio_rows[int(yi)][1] is None else f"{v:.2f}"
        ha = "left" if v >= 0 else "right"
        offset = max_abs * 0.03
        ax_ratio.text(
            v + (offset if v >= 0 else -offset),
            yi,
            label_txt,
            va="center",
            ha=ha,
            color=DARK_TEXT,
            fontsize=8.5,
        )
    ax_ratio.axvline(0.0, color=DARK_MUTED, lw=0.9)
    ax_ratio.set_yticks(y_pos)
    ax_ratio.set_yticklabels([r[0] for r in ratio_rows_plot], fontsize=9)
    ax_ratio.invert_yaxis()
    ax_ratio.set_xlim(-max_abs, max_abs)
    ax_ratio.set_title("Ratios ajustados por riesgo (IC bootstrap 95% en Sharpe/Sortino)")

    up = _num(bench.get("upside_capture_pct")) or 0.0
    down = _num(bench.get("downside_capture_pct")) or 0.0
    cap_vals = [up, down]
    cap_colors = [COL_PASS if up >= 100.0 else COL_WARN, COL_PASS if down <= 100.0 else COL_FAIL]
    ax_cap.bar([0, 1], cap_vals, color=cap_colors, width=0.55)
    ax_cap.axhline(100.0, color=DARK_MUTED, ls="--", lw=1.1)
    cap_max = max(cap_vals + [100.0]) * 1.22
    ax_cap.set_ylim(0, cap_max)
    for xi, vi in enumerate(cap_vals):
        ax_cap.text(
            xi, vi + cap_max * 0.02, f"{vi:.1f}%", ha="center", color=DARK_TEXT, fontsize=9.5
        )
    ax_cap.set_xticks([0, 1])
    ax_cap.set_xticklabels(["Captura alcista", "Captura bajista"])
    ax_cap.set_ylabel("% vs benchmark")
    cap_ratio = _num(bench.get("capture_ratio"))
    cap_note = f"Capture ratio: {cap_ratio:.2f}" if cap_ratio is not None else "Capture ratio: N/D"
    ax_cap.set_title(f"Captura alcista / bajista · {cap_note}")

    episodes = risk.get("top_drawdowns") or []
    if episodes:
        eps = list(reversed(episodes[:5]))
        dd_vals = [abs(float(e.get("depth_pct", 0.0))) * 100.0 for e in eps]
        dd_lbls = [f"{e.get('start', '?')} → {e.get('trough', '?')}" for e in eps]
        yd = np.arange(len(eps))
        ax_dd.barh(yd, dd_vals, color=COL_FAIL, height=0.58, alpha=0.85)
        for yi, ep, depth in zip(yd, eps, dd_vals, strict=False):
            rec = ep.get("recovery_bars")
            extra = "en curso" if ep.get("ongoing") else f"rec {rec} b"
            ax_dd.text(
                depth + max(dd_vals) * 0.015,
                yi,
                f"-{depth:.1f}% · {int(ep.get('length_bars', 0))} b · {extra}",
                va="center",
                color=DARK_TEXT,
                fontsize=8.5,
            )
        ax_dd.set_yticks(yd)
        ax_dd.set_yticklabels(dd_lbls, fontsize=8.5)
        ax_dd.set_xlim(0, max(dd_vals) * 1.55)
        ax_dd.set_xlabel("Profundidad (%)")
        ui_val = _num(risk.get("ulcer_index_pct"))
        mt_val = _num(ra.get("martin_ratio"))
        extra_title = (
            f" · UI {ui_val:.2f}% · Martin {mt_val:.2f}"
            if ui_val is not None and mt_val is not None
            else ""
        )
        ax_dd.set_title(f"Peores drawdowns (profundidad y duración){extra_title}", fontsize=10.5)
    else:
        ax_dd.text(
            0.5,
            0.5,
            "Sin episodios de drawdown",
            ha="center",
            va="center",
            transform=ax_dd.transAxes,
            color=DARK_MUTED,
        )
        ax_dd.set_title("Peores drawdowns (profundidad y duración)")

    psr = _num(ra.get("psr"))
    psr_pct = (psr if psr is not None else 0.0) * 100.0
    bars_n = _num(perf.get("bars")) or 0.0
    min_trl = _num(ra.get("min_track_record_length_bars"))
    tr_pct = min(200.0, (bars_n / min_trl * 100.0) if min_trl and min_trl > 0 else 100.0)
    ev_vals = [psr_pct, tr_pct]
    ev_colors = [
        COL_PASS if psr_pct >= 95.0 else COL_WARN,
        COL_PASS if tr_pct >= 100.0 else COL_WARN,
    ]
    ax_ev.barh([0, 1], ev_vals, color=ev_colors, height=0.5)
    ax_ev.axvline(95.0, color=DARK_MUTED, ls=":", lw=1.0)
    ax_ev.axvline(100.0, color=DARK_MUTED, ls="--", lw=1.0)
    ax_ev.text(
        min(psr_pct, 190.0) + 3.0,
        0,
        f"{psr_pct:.1f}% (meta ≥95%)",
        va="center",
        color=DARK_TEXT,
        fontsize=9,
    )
    tr_txt = (
        f"{bars_n:.0f} / {min_trl:.0f} barras ({tr_pct:.0f}%)"
        if min_trl is not None
        else f"{bars_n:.0f} barras · MinTRL no requerido"
    )
    ax_ev.text(min(tr_pct, 190.0) + 3.0, 1, tr_txt, va="center", color=DARK_TEXT, fontsize=9)
    ax_ev.set_yticks([0, 1])
    ax_ev.set_yticklabels(["PSR (P[Sharpe>0])", "Track record vs MinTRL 95%"], fontsize=9)
    ax_ev.invert_yaxis()
    ax_ev.set_xlim(0, 225.0)
    ax_ev.set_xlabel("%")
    ax_ev.set_title("Evidencia estadística: PSR y longitud mínima de historial", fontsize=10.5)

    fig.suptitle(
        "Perfil de métricas (todas las cifras como parte del gráfico)",
        color=DARK_TEXT,
        fontsize=13,
        fontweight="semibold",
    )
    fig.savefig(p12, dpi=140)
    plt.close(fig)
    generated["perfil_metricas"] = p12

    return generated


_HTML_CHART_TITLES: dict[str, str] = {
    "01_equity_drawdown": "Equity y drawdown",
    "02_retornos_vs_benchmark": "Retornos vs benchmark",
    "03_histograma_retornos_var": "Histograma de retornos, VaR y CVaR",
    "04_scatter_beta": "Dispersión alpha / beta",
    "05_walk_forward_oos": "Walk-forward OOS",
    "06_sensibilidad_parametros": "Sensibilidad de parámetros ±20%",
    "07_coin_toss_null_vs_real": "Coin toss: real vs nulo",
    "08_monte_carlo_mdd": "Monte Carlo del max drawdown",
    "09_heatmap_sensibilidad": "Heatmap 2D de sensibilidad",
    "10_regimenes_gmm": "Regímenes GMM",
    "11_diagnostico_datos": "Diagnóstico de datos",
    "12_perfil_metricas": "Perfil de métricas",
}


def export_html_report(exp_dir: str | Path) -> str:
    """Genera un reporte HTML autocontenido solo con gráficos (sin resúmenes en texto)."""
    import base64
    import html

    root = Path(exp_dir)
    cfg = json.loads((root / "config.json").read_text(encoding="utf-8"))
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))

    checks_html = "".join(
        f"<li style='color:{'#3fbf8f' if ok else '#ff6b7a'}'>"
        f"{'✓' if ok else '✕'} {html.escape(k)}</li>"
        for k, ok in manifest.get("checks", {}).items()
    )

    figures_html = ""
    charts_dir = root / "graficos"
    if charts_dir.exists():
        for png in sorted(charts_dir.glob("*.png")):
            b64 = base64.b64encode(png.read_bytes()).decode("ascii")
            title = _HTML_CHART_TITLES.get(png.stem, png.stem.replace("_", " ").capitalize())
            figures_html += (
                f"<figure><figcaption>{html.escape(title)}</figcaption>"
                f"<img src='data:image/png;base64,{b64}' alt='{html.escape(title)}'/></figure>"
            )

    verdict = manifest.get("verdict", "FAIL")
    color = "#1b7a4f" if verdict == "PASS" else "#b3323e"
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reporte {html.escape(cfg.get('experiment_name', root.name))}</title>
<style>
body{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;max-width:1060px;margin:28px auto;
padding:0 20px;background:#0d1014;color:#edf1f7;line-height:1.45}}
.badge{{display:inline-block;padding:6px 14px;border-radius:6px;
background:{color};color:#fff;font-weight:700;vertical-align:middle}}
.meta{{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:13px;color:#9aa7ba}}
ul{{columns:2;gap:28px;padding-left:20px}}
figure{{margin:22px 0;padding:12px;border:1px solid rgba(255,255,255,0.1);
border-radius:10px;background:#13171e}}
figcaption{{margin:0 0 10px;font-size:14px;font-weight:600;color:#edf1f7}}
figure img{{display:block;width:100%;height:auto;border-radius:6px}}
code{{background:#191f28;padding:2px 5px;border-radius:4px}}
h1{{font-size:28px;letter-spacing:-0.01em}}
h2{{font-size:16px;text-transform:uppercase;letter-spacing:0.08em;color:#9aa7ba;margin-top:28px}}
</style></head><body>
<h1>{html.escape(cfg.get('experiment_name', root.name))} <span class="badge">{verdict}</span></h1>
<p class="meta">ID: {html.escape(manifest.get('exp_id', ''))}
 · Trial #{manifest.get('trial_id', '')}
· N_trials: {manifest.get('n_trials_strategy', '')}
· SHA-256: <code>{html.escape(str(manifest.get('data_sha256', ''))[:16])}</code>
· Git: <code>{html.escape(str(manifest.get('git_commit', '')))}</code></p>
<p><strong>Hipótesis:</strong> {html.escape(cfg.get('hypothesis', ''))}</p>
<h2>Checks pre-registrados</h2><ul>{checks_html}</ul>
<h2>Gráficos</h2>{figures_html}
</body></html>"""


def save_experiment_bundle(
    exp_dir: str | Path,
    *,
    config: ExperimentConfig,
    manifest: dict[str, Any],
    result: BacktestResult,
    metrics: dict[str, Any],
    validation: dict[str, Any],
    benchmark_returns: pd.Series | None = None,
) -> dict[str, Path]:
    """Guarda carpeta autocontenida del experimento (config, manifest, parquets, json, png)."""
    root = Path(exp_dir)
    root.mkdir(parents=True, exist_ok=True)
    charts_dir = root / "graficos"

    (root / "config.json").write_text(config.model_dump_json(indent=2), encoding="utf-8")
    (root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=_json_default), encoding="utf-8"
    )
    (root / "metricas.json").write_text(
        json.dumps(metrics, indent=2, default=_json_default), encoding="utf-8"
    )
    (root / "validacion.json").write_text(
        json.dumps(validation, indent=2, default=_json_default), encoding="utf-8"
    )

    result.equity_curve.to_parquet(root / "equity.parquet", engine="pyarrow")
    if benchmark_returns is not None and len(benchmark_returns) > 0:
        bm_df = pd.DataFrame({"benchmark_returns": benchmark_returns.astype(float)})
        bm_df.to_parquet(root / "benchmark.parquet", engine="pyarrow")
    if len(result.trades) > 0:
        result.trades.to_parquet(root / "trades.parquet", engine="pyarrow")
    if len(result.fills) > 0:
        result.fills.to_parquet(root / "fills.parquet", engine="pyarrow")

    return generate_all_charts(
        result, metrics, validation, charts_dir, benchmark_returns=benchmark_returns
    )
