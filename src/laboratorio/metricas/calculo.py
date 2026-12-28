"""Metricas propias auditables con periods_per_year dinamico e intervalos bootstrap."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

from laboratorio.ingesta.loader import align_series_calendar
from laboratorio.schemas import BacktestResult


def _rf_per_period(risk_free_rate_annual: float, periods_per_year: int) -> float:
    return (1.0 + risk_free_rate_annual) ** (1.0 / periods_per_year) - 1.0


def sharpe_ratio(
    returns: pd.Series | np.ndarray,
    periods_per_year: int,
    risk_free_rate_annual: float = 0.0,
) -> float:
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 2:
        return 0.0
    rf_p = _rf_per_period(risk_free_rate_annual, periods_per_year)
    excess = arr - rf_p
    std = float(np.std(excess, ddof=1))
    if std <= 1e-12:
        return 0.0
    return float(np.mean(excess) / std * np.sqrt(periods_per_year))


def sortino_ratio(
    returns: pd.Series | np.ndarray,
    periods_per_year: int,
    risk_free_rate_annual: float = 0.0,
) -> float:
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 2:
        return 0.0
    rf_p = _rf_per_period(risk_free_rate_annual, periods_per_year)
    excess = arr - rf_p
    downside = np.minimum(excess, 0.0)
    downside_dev = float(np.sqrt(np.mean(downside**2)))
    if downside_dev <= 1e-12:
        return 0.0
    return float(np.mean(excess) / downside_dev * np.sqrt(periods_per_year))


def omega_ratio(
    returns: pd.Series | np.ndarray,
    threshold_per_period: float = 0.0,
) -> float:
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) == 0:
        return 0.0
    diff = arr - threshold_per_period
    gains = float(np.sum(np.maximum(diff, 0.0)))
    losses = float(np.sum(np.maximum(-diff, 0.0)))
    if losses <= 1e-12:
        return float("inf") if gains > 0 else 1.0
    return gains / losses


def downside_deviation(
    returns: pd.Series | np.ndarray,
    periods_per_year: int,
    minimum_acceptable_return: float = 0.0,
) -> float:
    """Desviacion a la baja anualizada respecto a un MAR por barra."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) == 0 or periods_per_year <= 0:
        return 0.0
    downside = np.minimum(arr - minimum_acceptable_return, 0.0)
    return float(np.sqrt(np.mean(downside**2)) * np.sqrt(periods_per_year))


def tail_ratio(returns: pd.Series | np.ndarray) -> float | None:
    """Tail ratio: cola derecha (p95) frente a cola izquierda (|p5|)."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 5:
        return None
    right = float(np.quantile(arr, 0.95))
    left = float(np.quantile(arr, 0.05))
    if left >= -1e-12:
        return None
    return float(max(right, 0.0) / abs(left))


def gain_to_pain_ratio(returns: pd.Series | np.ndarray) -> float | None:
    """Gain-to-Pain: ganancia neta total dividida por la suma de perdidas."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) == 0:
        return None
    losses = float(-arr[arr < 0].sum())
    if losses <= 1e-12:
        return None
    return float(arr.sum() / losses)


def ulcer_index(equity: pd.Series) -> dict[str, float]:
    """Ulcer Index (RMS del drawdown %) y Pain Index (media de |drawdown| %)."""
    eq = pd.Series(equity, dtype=float).dropna()
    if eq.empty:
        return {"ulcer_index_pct": 0.0, "pain_index_pct": 0.0}
    peak = eq.cummax()
    dd_pct = (eq / peak - 1.0) * 100.0
    return {
        "ulcer_index_pct": float(np.sqrt(np.mean(dd_pct.to_numpy(dtype=float) ** 2))),
        "pain_index_pct": float(np.mean(np.abs(dd_pct.to_numpy(dtype=float)))),
    }


def trimmed_cagr(
    returns: pd.Series | np.ndarray,
    periods_per_year: int,
    *,
    trim_frac: float = 0.01,
    side: str = "top",
) -> float | None:
    """CAGR tras anular el top/bottom 1% de retornos por barra (fragilidad del PnL)."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if n < 20 or periods_per_year <= 0 or (arr <= -1.0).any():
        return None
    k = max(1, int(np.floor(n * trim_frac)))
    trimmed = arr.copy()
    if side == "top":
        idx = np.argpartition(arr, -k)[-k:]
        trimmed[idx] = 0.0
    elif side == "bottom":
        idx = np.argpartition(arr, k - 1)[:k]
        trimmed[idx] = 0.0
    elif side == "both":
        hi = np.argpartition(arr, -k)[-k:]
        lo = np.argpartition(arr, k - 1)[:k]
        trimmed[hi] = 0.0
        trimmed[lo] = 0.0
    else:
        raise ValueError("side debe ser 'top', 'bottom' o 'both'")
    growth = float(np.prod(1.0 + trimmed))
    if growth <= 0:
        return None
    return float(growth ** (periods_per_year / n) - 1.0)


def hac_mean_t_stat(returns: pd.Series | np.ndarray) -> dict[str, float]:
    """t-stat HAC (Newey-West Bartlett) de la media de retornos por barra."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if n < 10:
        return {"hac_mean_t_stat": 0.0, "hac_mean_se": 0.0, "hac_mean_maxlags": 0.0}
    lags = max(1, int(np.floor(4.0 * (n / 100.0) ** (2.0 / 9.0))))
    lags = min(lags, n - 2)
    mean = float(arr.mean())
    dev = arr - mean
    var = float(np.dot(dev, dev) / n)
    for lag in range(1, lags + 1):
        weight = 1.0 - lag / (lags + 1.0)
        gamma = float(np.dot(dev[lag:], dev[:-lag]) / n)
        var += 2.0 * weight * gamma
    var = max(var, 1e-18)
    se = float(np.sqrt(var / n))
    return {
        "hac_mean_t_stat": float(mean / se) if se > 1e-12 else 0.0,
        "hac_mean_se": se,
        "hac_mean_maxlags": float(lags),
    }


def cornish_fisher_var(returns: pd.Series | np.ndarray) -> dict[str, float | None]:
    """VaR modificado Cornish-Fisher 95/99 (None si n < 250 por inestabilidad)."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 250:
        return {"var_cf_95": None, "var_cf_99": None}
    mean = float(arr.mean())
    std = float(np.std(arr, ddof=1))
    if std <= 1e-12:
        return {"var_cf_95": mean, "var_cf_99": mean}
    skew = float(stats.skew(arr, bias=False))
    kurt_excess = float(stats.kurtosis(arr, fisher=True, bias=False))
    out: dict[str, float | None] = {}
    for conf, key in ((0.95, "var_cf_95"), (0.99, "var_cf_99")):
        z = float(stats.norm.ppf(1.0 - conf))
        z_cf = (
            z
            + (z**2 - 1.0) * skew / 6.0
            + (z**3 - 3.0 * z) * kurt_excess / 24.0
            - (2.0 * z**3 - 5.0 * z) * skew**2 / 36.0
        )
        out[key] = float(mean + z_cf * std)
    return out


def drawdown_episodes(equity: pd.Series, top_n: int = 5) -> list[dict[str, Any]]:
    """Episodios de drawdown (pico -> valle -> recuperacion) ordenados por profundidad."""
    eq = pd.Series(equity, dtype=float).dropna()
    if len(eq) < 2:
        return []
    vals = eq.to_numpy(dtype=float)
    labels = list(eq.index)

    def _lbl(pos: int) -> str:
        raw = labels[pos]
        if isinstance(raw, (pd.Timestamp,)) or hasattr(raw, "strftime"):
            try:
                return raw.strftime("%Y-%m-%d")
            except Exception:
                return str(raw)
        return str(raw)

    episodes: list[dict[str, Any]] = []
    peak_val = vals[0]
    peak_idx = 0
    in_dd = False
    trough_val = vals[0]
    trough_idx = 0
    for i in range(1, len(vals)):
        v = vals[i]
        if v >= peak_val:
            if in_dd:
                depth = trough_val / peak_val - 1.0 if peak_val > 0 else 0.0
                episodes.append(
                    {
                        "start": _lbl(peak_idx),
                        "trough": _lbl(trough_idx),
                        "end": _lbl(i),
                        "depth_pct": float(depth),
                        "length_bars": int(i - peak_idx),
                        "recovery_bars": int(i - trough_idx),
                        "ongoing": False,
                    }
                )
                in_dd = False
            peak_val = v
            peak_idx = i
        else:
            if not in_dd:
                in_dd = True
                trough_val = v
                trough_idx = i
            elif v < trough_val:
                trough_val = v
                trough_idx = i
    if in_dd:
        depth = trough_val / peak_val - 1.0 if peak_val > 0 else 0.0
        last_idx = len(vals) - 1
        episodes.append(
            {
                "start": _lbl(peak_idx),
                "trough": _lbl(trough_idx),
                "end": None,
                "depth_pct": float(depth),
                "length_bars": int(last_idx - peak_idx),
                "recovery_bars": None,
                "ongoing": True,
            }
        )
    episodes.sort(key=lambda e: e["depth_pct"])
    return episodes[:top_n]


def kelly_criterion(win_rate: float, win_loss_ratio: float) -> float | None:
    """Fraccion de Kelly f* = W - (1-W)/R para apuestas binarias."""
    if not (0.0 <= win_rate <= 1.0) or win_loss_ratio <= 1e-12:
        return None
    return float(win_rate - (1.0 - win_rate) / win_loss_ratio)


def system_quality_number(trade_returns: pd.Series | np.ndarray) -> float | None:
    """SQN (Van Tharp): sqrt(N) * media / desviacion tipica de retornos por trade."""
    arr = np.asarray(trade_returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 2:
        return None
    std = float(np.std(arr, ddof=1))
    if std <= 1e-12:
        return None
    return float(np.sqrt(len(arr)) * np.mean(arr) / std)


def max_consecutive_streaks(pnl: pd.Series | np.ndarray) -> tuple[int, int]:
    """Maxima racha consecutiva de trades ganadores y perdedores."""
    arr = np.asarray(pnl, dtype=float)
    arr = arr[np.isfinite(arr)]
    max_win = max_loss = cur_win = cur_loss = 0
    for v in arr:
        if v > 0:
            cur_win += 1
            cur_loss = 0
            max_win = max(max_win, cur_win)
        elif v < 0:
            cur_loss += 1
            cur_win = 0
            max_loss = max(max_loss, cur_loss)
        else:
            cur_win = cur_loss = 0
    return int(max_win), int(max_loss)


def calendar_breakdown(returns: pd.Series) -> dict[str, Any]:
    """Resumen calendario (anual y mensual) de una serie de retornos por barra."""
    empty_summary: dict[str, Any] = {
        "n_months": 0,
        "pct_positive_months": 0.0,
        "avg_month_return": 0.0,
        "best_month": None,
        "best_month_return": 0.0,
        "worst_month": None,
        "worst_month_return": 0.0,
        "pct_positive_years": 0.0,
    }
    s = pd.Series(returns).astype(float).dropna()
    if s.empty or not isinstance(s.index, pd.DatetimeIndex):
        return {"yearly": [], "monthly_summary": empty_summary}
    monthly = (1.0 + s).groupby([s.index.year, s.index.month]).prod() - 1.0
    yearly = (1.0 + s).groupby(s.index.year).prod() - 1.0
    yearly_rows = [
        {"year": int(y), "return_pct": round(float(v) * 100.0, 2)} for y, v in yearly.items()
    ]
    if len(monthly) == 0:
        return {"yearly": yearly_rows, "monthly_summary": empty_summary}
    best_idx = monthly.idxmax()
    worst_idx = monthly.idxmin()
    summary = {
        "n_months": int(len(monthly)),
        "pct_positive_months": float((monthly > 0).mean() * 100.0),
        "avg_month_return": float(monthly.mean()),
        "best_month": f"{int(best_idx[0])}-{int(best_idx[1]):02d}",
        "best_month_return": float(monthly.max()),
        "worst_month": f"{int(worst_idx[0])}-{int(worst_idx[1]):02d}",
        "worst_month_return": float(monthly.min()),
        "pct_positive_years": float((yearly > 0).mean() * 100.0) if len(yearly) else 0.0,
    }
    return {"yearly": yearly_rows, "monthly_summary": summary}


def compute_rolling_metrics(
    returns: pd.Series,
    periods_per_year: int,
    *,
    window: int = 60,
    benchmark_returns: pd.Series | None = None,
    risk_free_rate_annual: float = 0.0,
) -> list[dict[str, Any]]:
    """Serie rodante de Sharpe, Sortino, volatilidad, beta y correlacion."""
    ret = pd.Series(returns).astype(float).dropna()
    if len(ret) < 6 or periods_per_year <= 0:
        return []
    win = int(max(3, min(window, max(3, len(ret) // 2))))
    if win >= len(ret):
        win = max(2, len(ret) - 1)
    rf_p = _rf_per_period(risk_free_rate_annual, periods_per_year)
    bench: pd.Series | None = None
    if benchmark_returns is not None and len(benchmark_returns) > 1:
        s_ret, b_ret = align_series_calendar(ret, benchmark_returns, method="inner")
        if len(s_ret) >= win + 1:
            ret = s_ret
            bench = b_ret

    excess = ret - rf_p
    roll_mean = excess.rolling(win).mean()
    roll_std = excess.rolling(win).std(ddof=1)
    sqrt_ppy = float(np.sqrt(periods_per_year))
    roll_sharpe = roll_mean / roll_std.replace(0.0, np.nan) * sqrt_ppy
    roll_vol = ret.rolling(win).std(ddof=1) * sqrt_ppy
    down_rms = np.sqrt((np.minimum(excess, 0.0) ** 2).rolling(win).mean())
    roll_sortino = roll_mean / down_rms.replace(0.0, np.nan) * sqrt_ppy

    beta_s: pd.Series | None = None
    corr_s: pd.Series | None = None
    if bench is not None:
        b_var = bench.rolling(win).var(ddof=1)
        beta_s = ret.rolling(win).cov(bench) / b_var.replace(0.0, np.nan)
        corr_s = ret.rolling(win).corr(bench)

    def _num(v: Any, digits: int = 2) -> float | None:
        if v is None:
            return None
        try:
            fv = float(v)
        except (TypeError, ValueError):
            return None
        return round(fv, digits) if np.isfinite(fv) else None

    rows: list[dict[str, Any]] = []
    for i in range(win - 1, len(ret)):
        ts = ret.index[i]
        try:
            t_lbl = ts.strftime("%Y-%m-%d")
        except Exception:
            t_lbl = str(ts)
        row: dict[str, Any] = {
            "t": t_lbl,
            "sharpe": _num(roll_sharpe.iloc[i]),
            "sortino": _num(roll_sortino.iloc[i]),
            "vol_pct": _num(roll_vol.iloc[i] * 100.0 if np.isfinite(roll_vol.iloc[i]) else None),
            "beta": _num(beta_s.iloc[i]) if beta_s is not None else None,
            "corr": _num(corr_s.iloc[i]) if corr_s is not None else None,
        }
        rows.append(row)
    return rows


def compute_max_drawdown_stats(equity: pd.Series) -> dict[str, float]:
    """Calcula MDD %, MDD moneda, duracion maxima en barras y drawdown medio."""
    if len(equity) == 0:
        return {
            "max_drawdown_pct": 0.0,
            "max_drawdown_abs": 0.0,
            "max_drawdown_duration_bars": 0.0,
            "avg_drawdown_pct": 0.0,
            "avg_losing_drawdown_pct": 0.0,
        }
    peak = equity.cummax()
    dd_pct = (equity / peak) - 1.0
    dd_abs = equity - peak

    in_dd = dd_pct < 0
    max_dur = 0
    cur_dur = 0
    for flag in in_dd.to_numpy():
        if flag:
            cur_dur += 1
            if cur_dur > max_dur:
                max_dur = cur_dur
        else:
            cur_dur = 0

    losing_dd = dd_pct[dd_pct < 0]
    return {
        "max_drawdown_pct": float(dd_pct.min()),
        "max_drawdown_abs": float(dd_abs.min()),
        "max_drawdown_duration_bars": float(max_dur),
        "avg_drawdown_pct": float(dd_pct.mean()),
        "avg_losing_drawdown_pct": float(losing_dd.mean()) if len(losing_dd) > 0 else 0.0,
    }


def probabilistic_sharpe_ratio(
    observed_sharpe_annual: float,
    n_obs: int,
    *,
    skewness: float = 0.0,
    kurtosis: float = 3.0,
    benchmark_sharpe_annual: float = 0.0,
    periods_per_year: int = 252,
) -> dict[str, float | None]:
    """Probabilistic Sharpe Ratio y MinTRL (Bailey & Lopez de Prado, 2012)."""
    if n_obs < 3 or periods_per_year <= 0:
        return {"psr": 0.0, "z_stat": 0.0, "min_track_record_length_bars": None}
    sr_p = observed_sharpe_annual / np.sqrt(periods_per_year)
    sr_star_p = benchmark_sharpe_annual / np.sqrt(periods_per_year)
    denom_sq = 1.0 - skewness * sr_p + ((kurtosis - 1.0) / 4.0) * (sr_p**2)
    denom = float(np.sqrt(max(denom_sq, 1e-9)))
    z_stat = float((sr_p - sr_star_p) * np.sqrt(n_obs - 1) / denom)
    psr = float(stats.norm.cdf(z_stat))
    z_alpha = float(stats.norm.ppf(0.95))
    min_trl: float | None = None
    if sr_p > sr_star_p:
        min_trl = float(1.0 + denom_sq * (z_alpha / (sr_p - sr_star_p)) ** 2)
    return {
        "psr": psr,
        "z_stat": z_stat,
        "min_track_record_length_bars": min_trl,
    }


def compute_benchmark_metrics(
    strategy_returns: pd.Series,
    benchmark_returns: pd.Series,
    periods_per_year: int,
    risk_free_rate_annual: float = 0.0,
) -> dict[str, float]:
    """Regresion OLS (Alpha, Beta, R2, p-valores OLS y HAC Newey-West) + IR, Treynor y TE."""
    s_ret, b_ret = align_series_calendar(strategy_returns, benchmark_returns, method="inner")
    if len(s_ret) < 5 or float(b_ret.std(ddof=1)) <= 1e-12:
        return {
            "aligned_bars": float(len(s_ret)),
            "alpha_annual": 0.0,
            "alpha_pvalue": 1.0,
            "alpha_hac_pvalue": 1.0,
            "alpha_tstat": 0.0,
            "alpha_hac_tstat": 0.0,
            "alpha_se": 0.0,
            "beta": 0.0,
            "beta_pvalue": 1.0,
            "beta_hac_pvalue": 1.0,
            "beta_se": 0.0,
            "hac_maxlags": 1.0,
            "r_squared": 0.0,
            "correlation": 0.0,
            "tracking_error_annual": 0.0,
            "information_ratio": 0.0,
            "active_return_annual": 0.0,
            "batting_average_pct": 0.0,
            "beat_rate_12m_pct": None,
            "treynor_ratio": 0.0,
            "upside_capture_pct": 0.0,
            "downside_capture_pct": 0.0,
            "capture_ratio": None,
            "benchmark_total_return": 0.0,
            "benchmark_volatility_annual": 0.0,
            "benchmark_sharpe": 0.0,
        }

    rf_p = _rf_per_period(risk_free_rate_annual, periods_per_year)
    y = (s_ret - rf_p).to_numpy(dtype=float)
    x = (b_ret - rf_p).to_numpy(dtype=float)
    x_const = sm.add_constant(x)
    model = sm.OLS(y, x_const).fit()

    # Errores estandar robustos a heterocedasticidad y autocorrelacion (Newey-West)
    hac_maxlags = max(1, int(np.floor(4.0 * (len(y) / 100.0) ** (2.0 / 9.0))))
    hac_model = sm.OLS(y, x_const).fit(cov_type="HAC", cov_kwds={"maxlags": hac_maxlags})

    alpha_p = float(model.params[0])
    beta = float(model.params[1])
    alpha_annual = alpha_p * periods_per_year

    active = (s_ret - b_ret).to_numpy(dtype=float)
    te_annual = float(np.std(active, ddof=1) * np.sqrt(periods_per_year))
    info_ratio = (
        float(np.mean(active) * periods_per_year / te_annual) if te_annual > 1e-12 else 0.0
    )

    excess_annual = float(np.mean(y) * periods_per_year)
    treynor = excess_annual / beta if abs(beta) > 1e-12 else 0.0

    # Captura alcista/bajista y calidad estadistica del modelo
    up_mask = (b_ret > 0).to_numpy()
    down_mask = (b_ret < 0).to_numpy()
    s_np = s_ret.to_numpy(dtype=float)
    b_np = b_ret.to_numpy(dtype=float)
    up_capture = (
        float(s_np[up_mask].mean() / b_np[up_mask].mean() * 100.0)
        if up_mask.any() and abs(float(b_np[up_mask].mean())) > 1e-12
        else 0.0
    )
    down_capture = (
        float(s_np[down_mask].mean() / b_np[down_mask].mean() * 100.0)
        if down_mask.any() and abs(float(b_np[down_mask].mean())) > 1e-12
        else 0.0
    )
    capture_ratio = up_capture / down_capture if abs(down_capture) > 1e-12 else None
    corr = (
        float(np.corrcoef(s_np, b_np)[0, 1])
        if float(np.std(s_np)) > 1e-12 and float(np.std(b_np)) > 1e-12
        else 0.0
    )
    bench_vol = float(np.std(b_np, ddof=1) * np.sqrt(periods_per_year))
    bench_excess = b_np - rf_p
    bench_std = float(np.std(bench_excess, ddof=1))
    bench_sharpe = (
        float(np.mean(bench_excess) / bench_std * np.sqrt(periods_per_year))
        if bench_std > 1e-12
        else 0.0
    )
    beta_se = float(model.bse[1]) if np.isfinite(model.bse[1]) else 0.0
    alpha_se = float(model.bse[0]) if np.isfinite(model.bse[0]) else 0.0
    alpha_tstat = (
        float(alpha_p / alpha_se) if abs(alpha_se) > 1e-12 else 0.0
    )

    bench_total = float((1.0 + b_ret).prod() - 1.0)
    active_return_annual = float(np.mean(active) * periods_per_year)
    batting_average = float((s_np > b_np).mean() * 100.0) if len(s_np) else 0.0
    beat_rate_12m: float | None = None
    roll_win = int(periods_per_year)
    if len(s_np) >= roll_win + 1 and roll_win >= 20 and (1.0 + s_np > 0).all():
        s_log = pd.Series(np.log1p(s_np)).rolling(roll_win).sum()
        b_log = pd.Series(np.log1p(b_np)).rolling(roll_win).sum()
        diff = (s_log - b_log).dropna()
        if len(diff):
            beat_rate_12m = float((diff > 0).mean() * 100.0)
    alpha_hac_tstat = (
        float(hac_model.params[0] / hac_model.bse[0])
        if np.isfinite(hac_model.bse[0]) and abs(float(hac_model.bse[0])) > 1e-12
        else 0.0
    )
    return {
        "aligned_bars": float(len(s_ret)),
        "alpha_annual": alpha_annual,
        "alpha_pvalue": float(model.pvalues[0]),
        "alpha_hac_pvalue": float(hac_model.pvalues[0]),
        "alpha_tstat": alpha_tstat,
        "alpha_hac_tstat": alpha_hac_tstat,
        "alpha_se": alpha_se,
        "beta": beta,
        "beta_pvalue": float(model.pvalues[1]),
        "beta_hac_pvalue": float(hac_model.pvalues[1]),
        "beta_se": beta_se,
        "hac_maxlags": float(hac_maxlags),
        "r_squared": float(model.rsquared),
        "correlation": corr,
        "tracking_error_annual": te_annual,
        "information_ratio": info_ratio,
        "active_return_annual": active_return_annual,
        "batting_average_pct": batting_average,
        "beat_rate_12m_pct": beat_rate_12m,
        "treynor_ratio": treynor,
        "upside_capture_pct": up_capture,
        "downside_capture_pct": down_capture,
        "capture_ratio": capture_ratio,
        "benchmark_total_return": bench_total,
        "benchmark_volatility_annual": bench_vol,
        "benchmark_sharpe": bench_sharpe,
    }


def bootstrap_metric_ci(
    returns: pd.Series | np.ndarray,
    metric_fn: Any,
    *,
    n_bootstrap: int = 500,
    ci: float = 0.95,
    block_size: int = 5,
    seed: int = 42,
) -> dict[str, float]:
    """Intervalo de confianza mediante circular block bootstrap."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if n < 10:
        val = float(metric_fn(arr)) if n > 0 else 0.0
        return {"point": val, "low": val, "high": val}

    rng = np.random.default_rng(seed)
    bs = max(1, min(block_size, n))
    n_blocks = int(np.ceil(n / bs))
    samples = np.empty(n_bootstrap, dtype=float)

    for i in range(n_bootstrap):
        starts = rng.integers(0, n, size=n_blocks)
        idx = np.concatenate([(np.arange(s, s + bs) % n) for s in starts])[:n]
        samples[i] = float(metric_fn(arr[idx]))

    alpha = (1.0 - ci) / 2.0
    return {
        "point": float(metric_fn(arr)),
        "low": float(np.quantile(samples, alpha)),
        "high": float(np.quantile(samples, 1.0 - alpha)),
    }


def compute_all_metrics(
    result: BacktestResult,
    *,
    periods_per_year: int,
    risk_free_rate_annual: float = 0.0,
    benchmark_returns: pd.Series | None = None,
    omega_threshold_annual: float = 0.0,
    n_bootstrap: int = 500,
    seed: int = 42,
) -> dict[str, Any]:
    """Calcula el conjunto completo de metricas (secciones 8.1 a 8.6)."""
    eq_df = result.equity_curve
    equity = eq_df["equity"]
    rets = eq_df["returns"]
    n_bars = len(rets)

    total_return = float(result.final_equity / result.initial_capital - 1.0)
    years = n_bars / periods_per_year if periods_per_year > 0 else 0.0
    if years > 0 and result.final_equity > 0:
        cagr = float((result.final_equity / result.initial_capital) ** (1.0 / years) - 1.0)
    else:
        cagr = -1.0 if result.final_equity <= 0 else 0.0

    mean_ret_p = float(rets.mean()) if n_bars > 0 else 0.0
    ann_return = mean_ret_p * periods_per_year
    vol_ann = float(rets.std(ddof=1) * np.sqrt(periods_per_year)) if n_bars > 1 else 0.0

    neg_rets = rets[rets < 0]
    downside_dev = downside_deviation(rets, periods_per_year)

    var_95 = float(np.quantile(rets, 0.05)) if n_bars > 0 else 0.0
    var_99 = float(np.quantile(rets, 0.01)) if n_bars > 0 else 0.0
    tail_95 = rets[rets <= var_95]
    tail_99 = rets[rets <= var_99]
    cvar_95 = float(tail_95.mean()) if len(tail_95) > 0 else var_95
    cvar_99 = float(tail_99.mean()) if len(tail_99) > 0 else var_99
    worst_period = float(rets.min()) if n_bars > 0 else 0.0

    dd_stats = compute_max_drawdown_stats(equity)
    mdd_abs_pct = abs(dd_stats["max_drawdown_pct"])
    ulcer_stats = ulcer_index(equity)
    dd_eps = drawdown_episodes(equity, top_n=5)
    top3_depths = [abs(e["depth_pct"]) for e in dd_eps[:3] if abs(e["depth_pct"]) > 1e-12]
    sterling = cagr / float(np.mean(top3_depths)) if top3_depths else 0.0
    recovery_factor = total_return / mdd_abs_pct if mdd_abs_pct > 1e-12 else 0.0
    martin = (
        (cagr - risk_free_rate_annual) / (ulcer_stats["ulcer_index_pct"] / 100.0)
        if ulcer_stats["ulcer_index_pct"] > 1e-12
        else 0.0
    )
    sharpe = sharpe_ratio(rets, periods_per_year, risk_free_rate_annual)
    sortino = sortino_ratio(rets, periods_per_year, risk_free_rate_annual)
    calmar = cagr / mdd_abs_pct if mdd_abs_pct > 1e-12 else 0.0
    omega_thr_p = _rf_per_period(omega_threshold_annual, periods_per_year)
    omega = omega_ratio(rets, omega_thr_p)
    tail_ratio_val = tail_ratio(rets)
    gain_to_pain_val = gain_to_pain_ratio(rets)
    cf_var = cornish_fisher_var(rets)
    hac_mean = hac_mean_t_stat(rets)
    cagr_trim_top = trimmed_cagr(rets, periods_per_year, trim_frac=0.01, side="top")
    cagr_trim_bottom = trimmed_cagr(rets, periods_per_year, trim_frac=0.01, side="bottom")

    # Momentos de la distribucion
    if n_bars > 3 and float(rets.std(ddof=1)) > 1e-12:
        skewness = float(stats.skew(rets.to_numpy(dtype=float), bias=False))
        kurtosis = float(stats.kurtosis(rets.to_numpy(dtype=float), fisher=False, bias=False))
    else:
        skewness = 0.0
        kurtosis = 3.0

    psr_res = probabilistic_sharpe_ratio(
        sharpe,
        n_bars,
        skewness=skewness,
        kurtosis=kurtosis,
        periods_per_year=periods_per_year,
    )

    # Estadisticas de trades
    trades = result.trades
    n_trades = len(trades)
    if n_trades > 0:
        pnl = trades["net_pnl"].to_numpy(dtype=float)
        wins = pnl[pnl > 0]
        losses = pnl[pnl < 0]
        n_wins = int(len(wins))
        n_losses = int(len(losses))
        win_rate = n_wins / n_trades
        avg_win = float(wins.mean()) if n_wins > 0 else 0.0
        avg_loss = float(losses.mean()) if n_losses > 0 else 0.0
        win_loss_ratio = abs(avg_win / avg_loss) if abs(avg_loss) > 1e-12 else 0.0
        gross_wins = float(wins.sum()) if n_wins > 0 else 0.0
        gross_losses = float(abs(losses.sum())) if n_losses > 0 else 0.0
        profit_factor = gross_wins / gross_losses if gross_losses > 1e-12 else float("inf")
        expectancy = float(pnl.mean())
        avg_bars_held = float(trades["bars_held"].mean())
        r_vals = trades["r_multiple"].dropna()
        avg_r_multiple = float(r_vals.mean()) if len(r_vals) > 0 else None
        trade_ret_vals = (
            trades["return_pct"].astype(float).to_numpy(dtype=float)
            if "return_pct" in trades.columns
            else pnl
        )
        avg_trade_return = float(np.mean(trade_ret_vals))
        largest_win = float(pnl.max())
        largest_loss = float(pnl.min())
        sqn_val = system_quality_number(trade_ret_vals)
        kelly = kelly_criterion(win_rate, win_loss_ratio)
        max_win_streak, max_loss_streak = max_consecutive_streaks(pnl)
        pos_sum = float(wins.sum()) if n_wins > 0 else 0.0
        k_top = max(1, int(np.ceil(n_trades * 0.05)))
        pnl_sorted = np.sort(pnl)[::-1]
        top_5pct_pnl_share = float(pnl_sorted[:k_top].sum() / pos_sum) if pos_sum > 1e-12 else None
        net_ex_top5 = float(pnl_sorted[k_top:].sum()) if n_trades > k_top else 0.0
        net_ex_top_bottom5 = float(pnl_sorted[5:-5].sum()) if n_trades > 10 else 0.0
        held = trades["bars_held"].astype(float)
        held_wins = float(held[pnl > 0].mean()) if n_wins > 0 else None
        held_losses = float(held[pnl < 0].mean()) if n_losses > 0 else None
    else:
        n_wins = n_losses = 0
        win_rate = avg_win = avg_loss = win_loss_ratio = profit_factor = expectancy = 0.0
        avg_bars_held = 0.0
        avg_r_multiple = None
        avg_trade_return = largest_win = largest_loss = 0.0
        sqn_val = None
        kelly = None
        max_win_streak = max_loss_streak = 0
        top_5pct_pnl_share = None
        net_ex_top5 = 0.0
        net_ex_top_bottom5 = 0.0
        held_wins = held_losses = None

    # Costes y exposicion
    fills = result.fills
    if len(fills) > 0:
        traded_notional = float((fills["quantity"] * fills["exec_price"] * fills["fx_rate"]).sum())
    else:
        traded_notional = 0.0
    turnover = traded_notional / result.initial_capital if result.initial_capital > 0 else 0.0
    avg_exposure_pct = float(eq_df["exposure_pct"].mean()) if "exposure_pct" in eq_df else 0.0

    total_costs = (
        result.total_commission
        + result.total_slippage
        + result.total_spread
        + result.total_financing
    )
    gross_profit_total = result.closed_gross_pnl + result.unrealized_pnl_ref
    costs_pct_gross = (
        total_costs / abs(gross_profit_total) if abs(gross_profit_total) > 1e-12 else 0.0
    )

    sharpe_ci = bootstrap_metric_ci(
        rets,
        lambda x: sharpe_ratio(x, periods_per_year, risk_free_rate_annual),
        n_bootstrap=n_bootstrap,
        seed=seed,
    )
    sortino_ci = bootstrap_metric_ci(
        rets,
        lambda x: sortino_ratio(x, periods_per_year, risk_free_rate_annual),
        n_bootstrap=max(100, n_bootstrap // 2),
        seed=seed + 1,
    )
    calendar = calendar_breakdown(
        pd.Series(rets.to_numpy(dtype=float), index=eq_df.index)
        if n_bars > 0
        else pd.Series(dtype=float)
    )

    metrics: dict[str, Any] = {
        "performance": {
            "total_return": total_return,
            "cagr": cagr,
            "cagr_trimmed_top1": cagr_trim_top,
            "cagr_trimmed_bottom1": cagr_trim_bottom,
            "mean_return_per_period": mean_ret_p,
            "annualized_return": ann_return,
            "hac_mean_t_stat": hac_mean["hac_mean_t_stat"],
            "hac_mean_maxlags": hac_mean["hac_mean_maxlags"],
            "bars": n_bars,
            "years": years,
            "periods_per_year": periods_per_year,
        },
        "risk": {
            **dd_stats,
            "volatility_annual": vol_ann,
            "downside_deviation_annual": downside_dev,
            "var_95": var_95,
            "var_99": var_99,
            "var_cf_95": cf_var["var_cf_95"],
            "var_cf_99": cf_var["var_cf_99"],
            "cvar_95": cvar_95,
            "cvar_99": cvar_99,
            "worst_period_return": worst_period,
            "negative_periods": int(len(neg_rets)),
            "ulcer_index_pct": ulcer_stats["ulcer_index_pct"],
            "pain_index_pct": ulcer_stats["pain_index_pct"],
            "top_drawdowns": dd_eps,
        },
        "risk_adjusted": {
            "sharpe": sharpe,
            "sharpe_ci_95_low": sharpe_ci["low"],
            "sharpe_ci_95_high": sharpe_ci["high"],
            "sortino": sortino,
            "sortino_ci_95_low": sortino_ci["low"],
            "sortino_ci_95_high": sortino_ci["high"],
            "calmar": calmar,
            "omega": omega,
            "psr": psr_res["psr"],
            "psr_z_stat": psr_res["z_stat"],
            "min_track_record_length_bars": psr_res["min_track_record_length_bars"],
            "martin_ratio": martin,
            "sterling_ratio": sterling,
            "recovery_factor": recovery_factor,
        },
        "distribution_and_trades": {
            "skewness": skewness,
            "kurtosis": kurtosis,
            "tail_ratio": tail_ratio_val,
            "gain_to_pain_ratio": gain_to_pain_val,
            "n_trades": n_trades,
            "n_wins": n_wins,
            "n_losses": n_losses,
            "win_rate": win_rate,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "win_loss_ratio": win_loss_ratio,
            "profit_factor": profit_factor,
            "expectancy_per_trade": expectancy,
            "avg_r_multiple": avg_r_multiple,
            "avg_trade_return_pct": avg_trade_return,
            "avg_bars_held": avg_bars_held,
            "largest_win": largest_win,
            "largest_loss": largest_loss,
            "sqn": sqn_val,
            "kelly_fraction": kelly,
            "half_kelly": (kelly / 2.0) if kelly is not None else None,
            "max_consecutive_wins": max_win_streak,
            "max_consecutive_losses": max_loss_streak,
            "top_5pct_pnl_share": top_5pct_pnl_share,
            "net_pnl_ex_top5_trades": net_ex_top5,
            "net_pnl_ex_top_bottom5_trades": net_ex_top_bottom5,
            "avg_bars_held_wins": held_wins,
            "avg_bars_held_losses": held_losses,
        },
        "costs_and_structure": {
            "turnover": turnover,
            "avg_exposure_pct": avg_exposure_pct,
            "total_commission": result.total_commission,
            "total_slippage": result.total_slippage,
            "total_spread": result.total_spread,
            "total_financing": result.total_financing,
            "total_costs": total_costs,
            "gross_pnl_total": gross_profit_total,
            "costs_pct_of_abs_gross": costs_pct_gross,
            "liquidity_capped_orders": result.liquidity_capped_orders,
        },
        "calendar": calendar,
    }

    if benchmark_returns is not None:
        metrics["benchmark"] = compute_benchmark_metrics(
            rets,
            benchmark_returns,
            periods_per_year=periods_per_year,
            risk_free_rate_annual=risk_free_rate_annual,
        )

    return metrics
