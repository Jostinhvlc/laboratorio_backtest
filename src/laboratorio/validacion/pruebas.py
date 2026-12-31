"""Implementacion de las 11 pruebas de ruptura y falsificacion del laboratorio."""

from __future__ import annotations

import json
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import IsolationForest
from sklearn.mixture import GaussianMixture
from sklearn.model_selection import TimeSeriesSplit
from sklearn.preprocessing import StandardScaler
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.stattools import adfuller

from laboratorio.metricas.calculo import compute_max_drawdown_stats, sharpe_ratio
from laboratorio.motor import NautilusBacktestEngine
from laboratorio.schemas import BacktestResult, MarketProfile

EULER_MASCHERONI = 0.5772156649015329


def backtest_cache_key(
    engine: Any,
    bars_by_symbol: dict[str, pd.DataFrame],
    strategy_cls: type[Any],
    params: dict[str, Any],
    allow_short: bool,
) -> str:
    """Clave estable para reutilizar backtests identicos dentro de una corrida."""
    return json.dumps(
        {
            "strategy": f"{strategy_cls.__module__}.{strategy_cls.__qualname__}",
            "params": params,
            "allow_short": allow_short,
            "engine": id(engine),
            "bars": id(bars_by_symbol),
        },
        sort_keys=True,
        default=str,
    )


def run_cached_backtest(
    engine: NautilusBacktestEngine,
    bars_by_symbol: dict[str, pd.DataFrame],
    strategy_cls: type[Any],
    params: dict[str, Any],
    *,
    allow_short: bool,
    cache: dict[str, BacktestResult] | None = None,
) -> BacktestResult:
    """Ejecuta (o reutiliza) un backtest identico dentro de una misma corrida.

    El cache solo es seguro si se comparte entre llamadas con el mismo `engine`
    y el mismo `bars_by_symbol`; la clave incluye sus identidades.
    """
    if cache is None:
        strat = strategy_cls(params=params, allow_short=allow_short)
        return engine.run(bars_by_symbol, strategy=strat)
    key = backtest_cache_key(engine, bars_by_symbol, strategy_cls, params, allow_short)
    if key not in cache:
        strat = strategy_cls(params=params, allow_short=allow_short)
        cache[key] = engine.run(bars_by_symbol, strategy=strat)
    return cache[key]


# Alias interno retrocompatible
_run_cached = run_cached_backtest


def _union_timestamps(bars_by_symbol: dict[str, pd.DataFrame]) -> list[pd.Timestamp]:
    return sorted(set().union(*(df.index.tolist() for df in bars_by_symbol.values())))


def _slice_bars(
    bars_by_symbol: dict[str, pd.DataFrame],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> dict[str, pd.DataFrame]:
    sliced: dict[str, pd.DataFrame] = {}
    for sym, df in bars_by_symbol.items():
        part = df.loc[(df.index >= start_ts) & (df.index <= end_ts)]
        if len(part) > 0:
            sliced[sym] = part
    return sliced


def split_dev_holdout(
    bars_by_symbol: dict[str, pd.DataFrame],
    holdout_fraction: float = 0.25,
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame], pd.Timestamp]:
    """Separa estrictamente Desarrollo (IS+WF) y Holdout Vault sin solapamiento."""
    if not 0.0 < holdout_fraction < 0.6:
        raise ValueError("holdout_fraction debe estar en (0, 0.6).")
    all_ts = _union_timestamps(bars_by_symbol)
    if len(all_ts) < 20:
        raise ValueError("Muy pocas barras para dividir en Dev y Holdout.")
    split_idx = int(len(all_ts) * (1.0 - holdout_fraction))
    split_ts = all_ts[split_idx]
    dev_end = all_ts[split_idx - 1]
    dev_bars = _slice_bars(bars_by_symbol, all_ts[0], dev_end)
    holdout_bars = _slice_bars(bars_by_symbol, split_ts, all_ts[-1])
    return dev_bars, holdout_bars, split_ts


def coin_toss_test(
    bars_by_symbol: dict[str, pd.DataFrame],
    real_result: BacktestResult,
    profile: MarketProfile,
    *,
    allow_short: bool = True,
    n_simulations: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Prueba nula con >=1000 senales aleatorias igualando exposicion y turnover medio."""
    if n_simulations < 100:
        raise ValueError("Se requieren al menos 100 simulaciones (recomendado >= 1000).")

    symbols = sorted(bars_by_symbol.keys())
    all_ts = pd.DatetimeIndex(_union_timestamps(bars_by_symbol))
    ret_df = pd.DataFrame(index=all_ts, dtype=float)
    for sym in symbols:
        close = bars_by_symbol[sym]["close"].reindex(all_ts)
        ret_df[sym] = close.pct_change().fillna(0.0)
    ret_matrix = ret_df.to_numpy(dtype=float)  # (T, M)
    t_len, n_assets = ret_matrix.shape

    real_returns = real_result.equity_curve["returns"]
    real_sharpe = sharpe_ratio(
        real_returns, profile.periods_per_year, profile.risk_free_rate_annual
    )

    # Estimar exposicion y probabilidad de cambio (holding period medio) de la estrategia real
    target_exposure = float(
        np.clip(real_result.equity_curve["exposure_pct"].mean(), 0.05, 1.0)
    )
    if len(real_result.trades) > 0:
        avg_hold = max(2.0, float(real_result.trades["bars_held"].mean()))
    else:
        avg_hold = 20.0
    p_switch = float(np.clip(1.0 / avg_hold, 0.005, 0.5))

    # Coste proporcional ida/vuelta por cambio de posicion (en unidades de retorno)
    per_side_cost = (
        profile.commission_pct + (profile.slippage_bps + profile.spread_bps / 2.0) / 10_000.0
    )
    rf_p = (1.0 + profile.risk_free_rate_annual) ** (1.0 / profile.periods_per_year) - 1.0
    rng = np.random.default_rng(seed)
    possible_states = np.array([-1.0, 0.0, 1.0]) if allow_short else np.array([0.0, 1.0])
    n_states = len(possible_states)
    weight_per_asset = target_exposure / n_assets
    sqrt_ppy = float(np.sqrt(profile.periods_per_year))

    # Simulacion vectorizada por lotes: misma cadena de Markov que la version secuencial
    null_sharpes = np.empty(n_simulations, dtype=float)
    max_elems = 40_000_000
    chunk_size = max(1, min(n_simulations, max_elems // max(1, t_len * n_assets)))
    for start in range(0, n_simulations, chunk_size):
        k = min(chunk_size, n_simulations - start)
        switch_mask = rng.random((k, t_len, n_assets)) < p_switch
        choice_idx = rng.integers(0, n_states, size=(k, t_len, n_assets), dtype=np.int8)
        state_idx = rng.integers(0, n_states, size=(k, n_assets), dtype=np.int8)
        prev_shifted_val = possible_states[state_idx]
        port_ret = np.zeros((k, t_len), dtype=float)
        turnover = np.zeros((k, t_len), dtype=float)
        if t_len > 1:
            port_ret[:, 1] = (prev_shifted_val * ret_matrix[1]).sum(axis=1)
            turnover[:, 1] = np.abs(prev_shifted_val).sum(axis=1)
        for t in range(2, t_len):
            mask = switch_mask[:, t - 1, :]
            state_idx = np.where(mask, choice_idx[:, t - 1, :], state_idx)
            vals = possible_states[state_idx]
            port_ret[:, t] = (vals * ret_matrix[t]).sum(axis=1)
            turnover[:, t] = np.abs(vals - prev_shifted_val).sum(axis=1)
            prev_shifted_val = vals

        net_ret = (
            port_ret * weight_per_asset
            - turnover * weight_per_asset * per_side_cost
            - rf_p
        )
        std = net_ret.std(axis=1, ddof=1)
        mean = net_ret.mean(axis=1)
        sr_chunk = np.zeros(k, dtype=float)
        valid = std > 1e-12
        sr_chunk[valid] = mean[valid] / std[valid] * sqrt_ppy
        null_sharpes[start : start + k] = sr_chunk

    p_value = float((np.sum(null_sharpes >= real_sharpe) + 1) / (n_simulations + 1))
    percentile = float(np.mean(null_sharpes <= real_sharpe) * 100.0)
    return {
        "n_simulations": n_simulations,
        "real_sharpe": real_sharpe,
        "null_mean": float(np.mean(null_sharpes)),
        "null_median": float(np.median(null_sharpes)),
        "null_p90": float(np.quantile(null_sharpes, 0.90)),
        "null_p95": float(np.quantile(null_sharpes, 0.95)),
        "p_value": p_value,
        "percentile_rank": percentile,
        "null_sharpes": null_sharpes,
    }


def parameter_sensitivity_test(
    bars_by_symbol: dict[str, pd.DataFrame],
    engine: NautilusBacktestEngine,
    strategy_cls: type[Any],
    base_params: dict[str, Any],
    *,
    allow_short: bool = True,
    multipliers: tuple[float, ...] = (0.8, 0.9, 1.0, 1.1, 1.2),
    integer_params: set[str] | None = None,
    cache: dict[str, BacktestResult] | None = None,
) -> dict[str, Any]:
    """Varia cada parametro numerico +-10-20% y mide si existe meseta o pico aislado."""
    int_keys = integer_params or {"fast_window", "slow_window", "atr_window"}
    base_res = _run_cached(
        engine, bars_by_symbol, strategy_cls, base_params, allow_short=allow_short, cache=cache
    )
    base_sharpe = sharpe_ratio(
        base_res.equity_curve["returns"],
        engine.profile.periods_per_year,
        engine.profile.risk_free_rate_annual,
    )

    curves: dict[str, list[dict[str, float]]] = {}
    all_neighbor_sharpes: list[float] = []
    robust_neighbors = 0
    total_neighbors = 0

    for key, val in base_params.items():
        if not isinstance(val, (int, float)) or isinstance(val, bool) or val == 0:
            continue
        series_points: list[dict[str, float]] = []
        for mult in multipliers:
            new_val: int | float = val * mult
            if key in int_keys or isinstance(val, int):
                new_val = max(2, int(round(new_val)))
            trial_params = dict(base_params)
            trial_params[key] = new_val
            try:
                res = _run_cached(
                    engine,
                    bars_by_symbol,
                    strategy_cls,
                    trial_params,
                    allow_short=allow_short,
                    cache=cache,
                )
                sr = sharpe_ratio(
                    res.equity_curve["returns"],
                    engine.profile.periods_per_year,
                    engine.profile.risk_free_rate_annual,
                )
            except ValueError:
                continue
            series_points.append({"multiplier": mult, "value": float(new_val), "sharpe": sr})
            if abs(mult - 1.0) > 1e-9:
                all_neighbor_sharpes.append(sr)
                total_neighbors += 1
                if base_sharpe <= 0 or sr >= 0.5 * base_sharpe:
                    robust_neighbors += 1
        curves[key] = series_points

    plateau_ratio = robust_neighbors / total_neighbors if total_neighbors > 0 else 0.0
    return {
        "base_sharpe": base_sharpe,
        "plateau_ratio": plateau_ratio,
        "neighbor_mean_sharpe": (
            float(np.mean(all_neighbor_sharpes)) if all_neighbor_sharpes else base_sharpe
        ),
        "curves": curves,
    }


def timing_latency_test(
    bars_by_symbol: dict[str, pd.DataFrame],
    profile: MarketProfile,
    strategy_cls: type[Any],
    params: dict[str, Any],
    *,
    initial_capital: float = 100_000.0,
    sizing_mode: str = "compounding",
    risk_fraction_per_trade: float = 0.25,
    max_positions: int = 5,
    max_gross_leverage: float = 1.0,
    allow_short: bool = True,
    forward_lags: tuple[int, ...] = (0, 1, 2, 3),
    include_lookahead_cheat_check: bool = True,
) -> dict[str, Any]:
    """Evalua latencia +1, +2, +3 barras adelante (+ sanity check opcional -1)."""
    results: dict[str, dict[str, float]] = {}
    strat = strategy_cls(params=params, allow_short=allow_short)
    signals = strat.generate_signals(bars_by_symbol)

    for lag in forward_lags:
        eng = NautilusBacktestEngine(
            profile,
            initial_capital=initial_capital,
            sizing_mode=sizing_mode,
            risk_fraction_per_trade=risk_fraction_per_trade,
            max_positions=max_positions,
            max_gross_leverage=max_gross_leverage,
            signal_lag_bars=lag,
        )
        res = eng.run(bars_by_symbol, signals=signals)
        results[f"lag_+{lag}"] = {
            "sharpe": sharpe_ratio(
                res.equity_curve["returns"],
                profile.periods_per_year,
                profile.risk_free_rate_annual,
            ),
            "total_return": float(res.final_equity / res.initial_capital - 1.0),
        }

    cheat_check: dict[str, float] | None = None
    if include_lookahead_cheat_check:
        eng_cheat = NautilusBacktestEngine(
            profile,
            initial_capital=initial_capital,
            sizing_mode=sizing_mode,
            risk_fraction_per_trade=risk_fraction_per_trade,
            max_positions=max_positions,
            max_gross_leverage=max_gross_leverage,
            signal_lag_bars=-1,
            allow_lookahead_cheat=True,
        )
        res_cheat = eng_cheat.run(bars_by_symbol, signals=signals)
        cheat_check = {
            "note": "Solo sanity check de look-ahead; NO es prueba de robustez.",  # type: ignore[dict-item]
            "sharpe": sharpe_ratio(
                res_cheat.equity_curve["returns"],
                profile.periods_per_year,
                profile.risk_free_rate_annual,
            ),
            "total_return": float(res_cheat.final_equity / res_cheat.initial_capital - 1.0),
        }

    return {"forward_latency": results, "lookahead_cheat_sanity_check": cheat_check}


def silent_failure_test(
    trades_df: pd.DataFrame,
    initial_capital: float,
    *,
    drop_rates: tuple[float, ...] = (0.05, 0.10, 0.20),
    n_repeats: int = 200,
    seed: int = 42,
) -> dict[str, Any]:
    """Elimina aleatoriamente 5%, 10% y 20% de los trades y mide degradacion."""
    if len(trades_df) < 5:
        return {"warning": "Insuficientes trades para silent failure.", "results": {}}

    pnl = trades_df["net_pnl"].to_numpy(dtype=float)
    n = len(pnl)
    rng = np.random.default_rng(seed)
    base_total = float(pnl.sum() / initial_capital)

    out: dict[str, dict[str, float]] = {}
    for rate in drop_rates:
        keep_n = max(1, int(round(n * (1.0 - rate))))
        totals = np.empty(n_repeats, dtype=float)
        pfs = np.empty(n_repeats, dtype=float)
        for i in range(n_repeats):
            idx = rng.choice(n, size=keep_n, replace=False)
            sub = pnl[idx]
            totals[i] = float(sub.sum() / initial_capital)
            w = float(sub[sub > 0].sum())
            loss = float(abs(sub[sub < 0].sum()))
            pfs[i] = w / loss if loss > 1e-12 else 0.0
        out[f"drop_{int(rate * 100)}pct"] = {
            "median_return": float(np.median(totals)),
            "p5_return": float(np.quantile(totals, 0.05)),
            "pct_profitable": float(np.mean(totals > 0) * 100.0),
            "median_profit_factor": float(np.median(pfs)),
        }

    return {"base_trade_return": base_total, "results": out}


def monte_carlo_sequence_test(
    returns: pd.Series | np.ndarray,
    *,
    n_simulations: int = 1000,
    block_size: int = 5,
    ruin_drawdown_threshold: float = 0.50,
    seed: int = 42,
) -> dict[str, Any]:
    """Circular block bootstrap de retornos para estimar MDD esperado y prob. de ruina."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if n < 10:
        return {
            "n_simulations": 0,
            "mdd_p50": 0.0,
            "mdd_p95": 0.0,
            "mdd_p99": 0.0,
            "prob_ruin": 0.0,
            "mdd_distribution": np.array([]),
        }

    rng = np.random.default_rng(seed)
    bs = max(1, min(block_size, n))
    n_blocks = int(np.ceil(n / bs))
    offsets = np.arange(bs)
    mdds = np.empty(n_simulations, dtype=float)
    final_rets = np.empty(n_simulations, dtype=float)

    # Bootstrap circular por bloques vectorizado (por lotes para acotar memoria)
    max_elems = 8_000_000
    chunk = max(1, min(n_simulations, max_elems // max(1, n_blocks * bs)))
    for start in range(0, n_simulations, chunk):
        k = min(chunk, n_simulations - start)
        starts = rng.integers(0, n, size=(k, n_blocks))
        idx = ((starts[:, :, None] + offsets[None, None, :]) % n).reshape(k, n_blocks * bs)[:, :n]
        sim_ret = arr[idx]
        eq = np.cumprod(1.0 + sim_ret, axis=1)
        peak = np.maximum.accumulate(eq, axis=1)
        dd = (eq / peak) - 1.0
        mdds[start : start + k] = dd.min(axis=1)
        final_rets[start : start + k] = eq[:, -1] - 1.0

    prob_ruin = float(np.mean(mdds <= -abs(ruin_drawdown_threshold)))
    obs_eq = pd.Series(np.cumprod(1.0 + arr))
    obs_mdd = compute_max_drawdown_stats(obs_eq)["max_drawdown_pct"]

    return {
        "n_simulations": n_simulations,
        "observed_mdd": obs_mdd,
        "mdd_p50": float(np.quantile(mdds, 0.50)),
        "mdd_p95": float(np.quantile(mdds, 0.05)),
        "mdd_p99": float(np.quantile(mdds, 0.01)),
        "final_return_p05": float(np.quantile(final_rets, 0.05)),
        "final_return_p50": float(np.quantile(final_rets, 0.50)),
        "prob_ruin": prob_ruin,
        "mdd_distribution": mdds,
    }


def purged_walk_forward(
    bars_by_symbol: dict[str, pd.DataFrame],
    engine: NautilusBacktestEngine,
    strategy_cls: type[Any],
    params: dict[str, Any],
    *,
    allow_short: bool = True,
    n_splits: int = 5,
    train_ratio: float = 0.65,
    purge_bars: int = 5,
    embargo_bars: int = 5,
) -> dict[str, Any]:
    """Walk-forward secuencial con purge y embargo explicitos entre IS y OOS."""
    all_ts = _union_timestamps(bars_by_symbol)
    total = len(all_ts)
    if total < n_splits * 30:
        raise ValueError("Insuficientes barras para walk-forward con purge/embargo.")

    oos_len = max(15, int(total * (1.0 - train_ratio) / n_splits))
    gap = purge_bars + embargo_bars
    max_oos = (total - gap - 1) // n_splits
    if max_oos < 5:
        raise ValueError("Insuficientes barras para walk-forward con purge/embargo.")
    oos_len = max(5, min(oos_len, max_oos))
    windows: list[dict[str, Any]] = []
    is_sharpes: list[float] = []
    oos_sharpes: list[float] = []
    strat = strategy_cls(params=params, allow_short=allow_short)

    # TimeSeriesSplit con gap=purge+embargo: ventanas OOS crecientes y estrictamente futuras
    tscv = TimeSeriesSplit(n_splits=n_splits, test_size=oos_len, gap=gap)
    for k, (train_idx, test_idx) in enumerate(tscv.split(np.arange(total))):
        train_end_idx = int(train_idx[-1])
        oos_start_idx = int(test_idx[0])
        oos_end_idx = int(test_idx[-1])
        if train_end_idx < 30 or oos_start_idx <= train_end_idx:
            continue

        is_bars = _slice_bars(bars_by_symbol, all_ts[0], all_ts[train_end_idx])
        oos_bars = _slice_bars(bars_by_symbol, all_ts[oos_start_idx], all_ts[oos_end_idx])

        is_res = engine.run(is_bars, strategy=strat)
        oos_res = engine.run(oos_bars, strategy=strat)

        sr_is = sharpe_ratio(
            is_res.equity_curve["returns"],
            engine.profile.periods_per_year,
            engine.profile.risk_free_rate_annual,
        )
        sr_oos = sharpe_ratio(
            oos_res.equity_curve["returns"],
            engine.profile.periods_per_year,
            engine.profile.risk_free_rate_annual,
        )
        is_sharpes.append(sr_is)
        oos_sharpes.append(sr_oos)
        windows.append(
            {
                "window": k + 1,
                "is_start": all_ts[0].isoformat(),
                "is_end": all_ts[train_end_idx].isoformat(),
                "oos_start": all_ts[oos_start_idx].isoformat(),
                "oos_end": all_ts[oos_end_idx].isoformat(),
                "purge_bars": purge_bars,
                "embargo_bars": embargo_bars,
                "is_sharpe": sr_is,
                "oos_sharpe": sr_oos,
                "oos_return": float(oos_res.final_equity / oos_res.initial_capital - 1.0),
                "oos_mdd": float(oos_res.equity_curve["drawdown"].min()),
            }
        )

    mean_is = float(np.mean(is_sharpes)) if is_sharpes else 0.0
    mean_oos = float(np.mean(oos_sharpes)) if oos_sharpes else 0.0
    oos_is_ratio = mean_oos / mean_is if mean_is > 1e-6 else 0.0
    return {
        "n_windows": len(windows),
        "mean_is_sharpe": mean_is,
        "mean_oos_sharpe": mean_oos,
        "oos_is_ratio": oos_is_ratio,
        "pct_positive_oos": (
            float(np.mean([s > 0 for s in oos_sharpes]) * 100.0) if oos_sharpes else 0.0
        ),
        "gap_bars": gap,
        "cv_method": "TimeSeriesSplit(gap=purge+embargo)",
        "windows": windows,
    }


def cscv_pbo(
    returns_matrix: np.ndarray | pd.DataFrame,
    *,
    n_slices: int = 8,
) -> dict[str, Any]:
    """Probabilidad de Backtest Overfitting (PBO) mediante CSCV (Bailey et al., 2015)."""
    mat = np.asarray(returns_matrix, dtype=float)
    if mat.ndim != 2 or mat.shape[1] < 2:
        raise ValueError("returns_matrix debe tener forma (T, N_configuraciones >= 2).")
    if n_slices < 4 or n_slices % 2 != 0:
        raise ValueError("n_slices debe ser un entero par >= 4.")

    t_len, n_configs = mat.shape
    slice_len = t_len // n_slices
    if slice_len < 5:
        raise ValueError("Muy pocas observaciones por slice para CSCV.")
    mat = mat[: slice_len * n_slices]
    slices = [mat[i * slice_len : (i + 1) * slice_len] for i in range(n_slices)]

    half = n_slices // 2
    all_idx = set(range(n_slices))
    logits: list[float] = []

    for is_combo in combinations(range(n_slices), half):
        oos_combo = tuple(sorted(all_idx - set(is_combo)))
        is_mat = np.vstack([slices[i] for i in is_combo])
        oos_mat = np.vstack([slices[i] for i in oos_combo])

        is_std = np.std(is_mat, axis=0, ddof=1)
        oos_std = np.std(oos_mat, axis=0, ddof=1)
        is_sr = np.divide(
            np.mean(is_mat, axis=0),
            is_std,
            out=np.zeros(n_configs),
            where=is_std > 1e-12,
        )
        oos_sr = np.divide(
            np.mean(oos_mat, axis=0),
            oos_std,
            out=np.zeros(n_configs),
            where=oos_std > 1e-12,
        )

        best_is = int(np.argmax(is_sr))
        rank_oos = float(stats.rankdata(oos_sr)[best_is])
        omega = np.clip(rank_oos / (n_configs + 1.0), 1e-6, 1.0 - 1e-6)
        logits.append(float(np.log(omega / (1.0 - omega))))

    logits_arr = np.asarray(logits, dtype=float)
    pbo = float(np.mean(logits_arr <= 0.0))
    return {
        "pbo": pbo,
        "n_combinations": len(logits_arr),
        "n_configs": n_configs,
        "median_logit": float(np.median(logits_arr)),
    }


def deflated_sharpe_ratio(
    observed_sharpe_annual: float,
    n_obs: int,
    *,
    skewness: float = 0.0,
    kurtosis: float = 3.0,
    n_trials: int = 1,
    periods_per_year: int = 365,
    sr_std_trials_annual: float | None = None,
) -> dict[str, float]:
    """Deflated Sharpe Ratio (Bailey & Lopez de Prado, 2014) en base a N_trials real."""
    if n_obs < 10:
        return {"dsr": 0.0, "expected_max_sr_annual": 0.0, "n_trials": float(n_trials)}

    # Trabajar en unidades por periodo para la varianza del estimador
    sr_p = observed_sharpe_annual / np.sqrt(periods_per_year)
    if sr_std_trials_annual is None or sr_std_trials_annual <= 1e-9:
        sr_var_p = 1.0 / max(1, n_obs - 1)
    else:
        sr_var_p = (sr_std_trials_annual / np.sqrt(periods_per_year)) ** 2

    if n_trials <= 1:
        sr_star_p = 0.0
    else:
        z1 = float(stats.norm.ppf(1.0 - 1.0 / n_trials))
        z2 = float(stats.norm.ppf(1.0 - 1.0 / (n_trials * np.e)))
        sr_star_p = np.sqrt(sr_var_p) * ((1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)

    denom_sq = 1.0 - skewness * sr_p + ((kurtosis - 1.0) / 4.0) * (sr_p**2)
    denom = float(np.sqrt(max(denom_sq, 1e-9)))
    z_stat = (sr_p - sr_star_p) * np.sqrt(max(1, n_obs - 1)) / denom
    dsr = float(stats.norm.cdf(z_stat))
    return {
        "dsr": dsr,
        "expected_max_sr_annual": float(sr_star_p * np.sqrt(periods_per_year)),
        "z_stat": float(z_stat),
        "n_trials": float(n_trials),
    }


def regime_stress_test(
    strategy_returns: pd.Series,
    benchmark_close: pd.Series,
    *,
    periods_per_year: int = 365,
    risk_free_rate_annual: float = 0.0,
    sma_window: int = 200,
    trend_band: float = 0.02,
) -> dict[str, dict[str, float]]:
    """Clasificacion CAUSAL de regimenes (usa solo t-1) y metricas por regimen."""
    sma = benchmark_close.rolling(window=sma_window, min_periods=max(20, sma_window // 4)).mean()
    ratio = (benchmark_close / sma) - 1.0
    # shift(1) para garantizar causalidad estricta: el regimen de t se conoce al cierre de t-1
    ratio_causal = ratio.shift(1)

    labels = pd.Series("lateral", index=benchmark_close.index)
    labels[ratio_causal > trend_band] = "alcista"
    labels[ratio_causal < -trend_band] = "bajista"
    labels = labels.where(ratio_causal.notna(), other="sin_datos")

    joined = pd.concat(
        [strategy_returns.rename("ret"), labels.rename("regime")], axis=1, join="inner"
    )
    out: dict[str, dict[str, float]] = {}
    for regime in ("alcista", "bajista", "lateral"):
        sub = joined.loc[joined["regime"] == regime, "ret"]
        if len(sub) < 5:
            out[regime] = {"bars": float(len(sub)), "sharpe": 0.0, "total_return": 0.0}
            continue
        out[regime] = {
            "bars": float(len(sub)),
            "sharpe": sharpe_ratio(sub, periods_per_year, risk_free_rate_annual),
            "total_return": float((1.0 + sub).prod() - 1.0),
        }
    return out


def gmm_regime_stress_test(
    strategy_returns: pd.Series,
    benchmark_close: pd.Series,
    *,
    periods_per_year: int = 365,
    risk_free_rate_annual: float = 0.0,
    n_components: int = 3,
    train_fraction: float = 0.5,
    min_bars: int = 80,
    seed: int = 42,
) -> dict[str, Any]:
    """Clasificacion causal de regimenes con GaussianMixture (scikit-learn).

    Features conocidas al cierre de t-1: retorno 1 barra, volatilidad realizada 20
    barras y momentum 20 barras. El escalador y el GMM se ajustan SOLO en la primera
    mitad (train); la asignacion en cada barra usa el modelo congelado (sin look-ahead).
    """
    empty: dict[str, Any] = {
        "available": False,
        "reason": "Insuficientes barras para regimenes GMM.",
        "n_components": 0,
        "train_bars": 0,
        "bic": None,
        "features": ["ret_1", "vol_20", "mom_20"],
        "regimes": {},
    }
    if len(strategy_returns) < min_bars or len(benchmark_close) < min_bars:
        return empty

    b_ret = benchmark_close.pct_change()
    feats = pd.DataFrame(
        {
            "ret_1": b_ret.shift(1),
            "vol_20": b_ret.rolling(20, min_periods=10).std().shift(1),
            "mom_20": benchmark_close.pct_change(20).shift(1),
        },
        index=benchmark_close.index,
    )
    joined = pd.concat([strategy_returns.rename("ret"), feats], axis=1, join="inner").dropna()
    if len(joined) < max(min_bars, n_components * 15):
        return empty

    train_bars = max(min_bars // 2, int(len(joined) * float(np.clip(train_fraction, 0.2, 0.8))))
    train_bars = min(train_bars, len(joined) - 10)
    if train_bars < 20:
        return empty

    feature_cols = ["ret_1", "vol_20", "mom_20"]
    x_all = joined[feature_cols].to_numpy(dtype=float)
    x_train = x_all[:train_bars]
    scaler = StandardScaler().fit(x_train)
    x_train_s = scaler.transform(x_train)
    x_all_s = scaler.transform(x_all)

    k = int(min(n_components, max(2, train_bars // 15)))
    try:
        gmm = GaussianMixture(
            n_components=k,
            covariance_type="full",
            random_state=seed,
            n_init=3,
            reg_covar=1e-4,
        )
        gmm.fit(x_train_s)
        labels_raw = gmm.predict(x_all_s)
    except Exception as exc:  # pragma: no cover - guardia defensiva sklearn
        return {**empty, "reason": f"GMM fallo: {exc}"}

    # Ordenar clusters por riesgo esperado (ret_1 medio en train) y nombrar
    ret_1_train = joined["ret_1"].to_numpy(dtype=float)[:train_bars]
    train_labels = labels_raw[:train_bars]
    train_risk = {
        c: float(np.mean(ret_1_train[train_labels == c]))
        if np.any(train_labels == c)
        else 0.0
        for c in range(k)
    }
    order = sorted(range(k), key=lambda c: train_risk.get(c, 0.0))
    name_map: dict[int, str] = {}
    for pos, c in enumerate(order):
        if pos == 0:
            name_map[c] = "risk_off"
        elif pos == len(order) - 1:
            name_map[c] = "risk_on"
        else:
            name_map[c] = "neutral"

    joined = joined.copy()
    joined["regime"] = [name_map[int(c)] for c in labels_raw]
    n_eval = len(joined)
    regimes: dict[str, dict[str, float]] = {}
    for label in ("risk_on", "neutral", "risk_off"):
        if label not in name_map.values():
            continue
        sub = joined.loc[joined["regime"] == label, "ret"]
        bars = int(len(sub))
        if bars < 5:
            regimes[label] = {
                "bars": float(bars),
                "share_pct": float(bars / n_eval * 100.0),
                "sharpe": 0.0,
                "total_return": float((1.0 + sub).prod() - 1.0) if bars else 0.0,
                "mean_return": float(sub.mean()) if bars else 0.0,
            }
            continue
        regimes[label] = {
            "bars": float(bars),
            "share_pct": float(bars / n_eval * 100.0),
            "sharpe": sharpe_ratio(sub, periods_per_year, risk_free_rate_annual),
            "total_return": float((1.0 + sub).prod() - 1.0),
            "mean_return": float(sub.mean()),
        }

    return {
        "available": True,
        "method": "GaussianMixture + StandardScaler (features t-1, fit en train)",
        "n_components": float(k),
        "train_bars": float(train_bars),
        "eval_bars": float(n_eval),
        "bic": float(gmm.bic(x_train_s)),
        "aic": float(gmm.aic(x_train_s)),
        "features": feature_cols,
        "regimes": regimes,
    }


def data_quality_diagnostics(
    price_df: pd.DataFrame,
    *,
    symbol: str = "",
    periods_per_year: int = 365,
    seed: int = 42,
    contamination: float = 0.02,
    rolling_window: int = 20,
) -> dict[str, Any]:
    """Diagnostico descriptivo de calidad de datos (ADF, Ljung-Box, Jarque-Bera, IsolationForest).

    - ADF (statsmodels): estacionariedad de retornos vs precio.
    - Ljung-Box (statsmodels): autocorrelacion serial de retornos.
    - Jarque-Bera (scipy): normalidad de retornos.
    - IsolationForest (scikit-learn): outliers multivariados en retorno/volatilidad/volumen.
    """
    if "close" not in price_df.columns or len(price_df) < 30:
        return {"available": False, "symbol": symbol, "reason": "Insuficientes datos."}
    close = price_df["close"].astype(float)
    rets = close.pct_change().dropna()
    n = len(rets)
    if n < 20:
        return {"available": False, "symbol": symbol, "reason": "Insuficientes retornos."}

    out: dict[str, Any] = {
        "available": True,
        "symbol": symbol,
        "n_obs": int(n),
        "mean_return_bar": float(rets.mean()),
        "volatility_annual": float(rets.std(ddof=1) * np.sqrt(periods_per_year)),
        "skewness": float(stats.skew(rets.to_numpy(dtype=float), bias=False)),
        "kurtosis_excess": float(
            stats.kurtosis(rets.to_numpy(dtype=float), fisher=True, bias=False)
        ),
    }

    # ADF: estacionariedad de retornos (y contraste con niveles de precio)
    try:
        adf_ret = adfuller(
            rets.to_numpy(dtype=float), autolag="AIC", result_object=False
        )
        out["adf_returns_stat"] = float(adf_ret[0])
        out["adf_returns_pvalue"] = float(adf_ret[1])
        out["returns_stationary"] = bool(float(adf_ret[1]) < 0.05)
    except Exception:
        out["adf_returns_stat"] = 0.0
        out["adf_returns_pvalue"] = 1.0
        out["returns_stationary"] = False
    try:
        adf_price = adfuller(
            close.to_numpy(dtype=float), autolag="AIC", result_object=False
        )
        out["adf_price_stat"] = float(adf_price[0])
        out["adf_price_pvalue"] = float(adf_price[1])
        out["price_stationary"] = bool(float(adf_price[1]) < 0.05)
    except Exception:
        out["adf_price_stat"] = 0.0
        out["adf_price_pvalue"] = 1.0
        out["price_stationary"] = False

    # Ljung-Box: autocorrelacion serial en retornos
    lag = int(min(10, max(2, n // 10)))
    try:
        lb = acorr_ljungbox(rets.to_numpy(dtype=float), lags=[lag], return_df=True)
        out["ljung_box_lag"] = int(lag)
        out["ljung_box_stat"] = float(lb["lb_stat"].iloc[0])
        out["ljung_box_pvalue"] = float(lb["lb_pvalue"].iloc[0])
    except Exception:
        out["ljung_box_lag"] = lag
        out["ljung_box_stat"] = 0.0
        out["ljung_box_pvalue"] = 1.0
    out["autocorrelation_detected"] = bool(out["ljung_box_pvalue"] < 0.05)

    # Jarque-Bera: normalidad
    jb_stat, jb_p = stats.jarque_bera(rets.to_numpy(dtype=float))
    out["jarque_bera_stat"] = float(jb_stat)
    out["jarque_bera_pvalue"] = float(jb_p)
    out["non_normal_returns"] = bool(float(jb_p) < 0.05)

    # IsolationForest: outliers multivariados (retorno, |retorno|, vol previa, volumen)
    vol_series = rets.rolling(rolling_window, min_periods=rolling_window // 2).std().shift(1)
    feat = pd.DataFrame(
        {
            "ret": rets,
            "abs_ret": rets.abs(),
            "vol_prev": vol_series,
        },
        index=rets.index,
    )
    has_volume = (
        "volume" in price_df.columns
        and float(pd.to_numeric(price_df["volume"], errors="coerce").fillna(0.0).sum()) > 0
    )
    if has_volume:
        vol_col = pd.to_numeric(price_df["volume"], errors="coerce").fillna(0.0)
        volu = np.log1p(vol_col.reindex(rets.index).clip(lower=0.0))
        feat["log_volume_z"] = (volu - volu.mean()) / (float(volu.std(ddof=0)) + 1e-12)
    feat = feat.replace([np.inf, -np.inf], np.nan).dropna()

    n_outliers = 0
    outlier_list: list[str] = []
    outlier_share = 0.0
    mean_out = 0.0
    mean_in = float(feat["ret"].mean()) if len(feat) else 0.0
    if len(feat) >= 30:
        contam = float(np.clip(contamination, 0.01, 0.2))
        iso = IsolationForest(n_estimators=120, contamination=contam, random_state=seed)
        labels = iso.fit_predict(feat.to_numpy(dtype=float))
        mask = labels == -1
        n_outliers = int(mask.sum())
        outlier_share = float(n_outliers / len(feat) * 100.0)
        if n_outliers > 0:
            mean_out = float(feat.loc[mask, "ret"].mean())
            outlier_list = [ts.isoformat() for ts in feat.index[mask][:12]]
        if (~mask).any():
            mean_in = float(feat.loc[~mask, "ret"].mean())

    out.update(
        {
            "isolation_forest_used": bool(len(feat) >= 30),
            "n_outliers_if": n_outliers,
            "outlier_share_pct": outlier_share,
            "outlier_mean_return": mean_out,
            "normal_mean_return": mean_in,
            "outlier_timestamps": outlier_list,
            "volume_feature": bool(has_volume),
        }
    )
    return out


def friction_stress_test(
    bars_by_symbol: dict[str, pd.DataFrame],
    profile: MarketProfile,
    strategy: Any,
    *,
    factor: float = 2.0,
    initial_capital: float = 100_000.0,
    sizing_mode: str = "compounding",
    risk_fraction_per_trade: float = 0.25,
    max_positions: int = 5,
    max_gross_leverage: float = 1.0,
) -> dict[str, Any]:
    """Ejecuta el backtest con friccion escalada (por defecto 2x)."""
    stressed_profile = profile.scaled_friction(factor)
    eng = NautilusBacktestEngine(
        stressed_profile,
        initial_capital=initial_capital,
        sizing_mode=sizing_mode,
        risk_fraction_per_trade=risk_fraction_per_trade,
        max_positions=max_positions,
        max_gross_leverage=max_gross_leverage,
    )
    res = eng.run(bars_by_symbol, strategy=strategy)
    sr = sharpe_ratio(
        res.equity_curve["returns"],
        profile.periods_per_year,
        profile.risk_free_rate_annual,
    )
    total_ret = float(res.final_equity / res.initial_capital - 1.0)
    return {
        "friction_factor": factor,
        "sharpe": sr,
        "total_return": total_ret,
        "total_costs": (
            res.total_commission + res.total_slippage + res.total_spread + res.total_financing
        ),
        "survives": bool(total_ret > 0 and sr > 0),
    }


def outlier_dependence_test(
    trades_df: pd.DataFrame,
    initial_capital: float,
    *,
    trim_pct: float = 0.05,
) -> dict[str, float]:
    """Evalua el impacto de eliminar top/bottom 5% y SOLO top 5% de trades."""
    if len(trades_df) < 10:
        return {
            "base_return": 0.0,
            "trimmed_both_return": 0.0,
            "without_top_winners_return": 0.0,
            "trimmed_profit_factor": 0.0,
        }
    pnl = np.sort(trades_df["net_pnl"].to_numpy(dtype=float))
    k = max(1, int(np.floor(len(pnl) * trim_pct)))
    trimmed_both = pnl[k:-k] if len(pnl) > 2 * k else pnl
    no_top = pnl[:-k] if len(pnl) > k else pnl

    w = float(trimmed_both[trimmed_both > 0].sum())
    loss = float(abs(trimmed_both[trimmed_both < 0].sum()))
    pf = w / loss if loss > 1e-12 else 0.0

    return {
        "n_trimmed_each_side": float(k),
        "base_return": float(pnl.sum() / initial_capital),
        "trimmed_both_return": float(trimmed_both.sum() / initial_capital),
        "without_top_winners_return": float(no_top.sum() / initial_capital),
        "trimmed_profit_factor": pf,
    }


def parameter_heatmap_2d(
    bars_by_symbol: dict[str, pd.DataFrame],
    engine: NautilusBacktestEngine,
    strategy_cls: type[Any],
    base_params: dict[str, Any],
    param_x: str,
    param_y: str,
    *,
    allow_short: bool = True,
    multipliers: tuple[float, ...] = (0.7, 0.85, 1.0, 1.15, 1.3),
    integer_params: set[str] | None = None,
    cache: dict[str, BacktestResult] | None = None,
) -> dict[str, Any]:
    """Construye una matriz 2D de Sharpe variando dos parametros clave simultaneamente."""
    if param_x not in base_params or param_y not in base_params:
        return {"param_x": param_x, "param_y": param_y, "x_values": [], "y_values": [], "z": []}

    int_keys = integer_params or {
        "fast_window",
        "slow_window",
        "atr_window",
        "entry_window",
        "exit_window",
        "rsi_window",
    }
    base_x = base_params[param_x]
    base_y = base_params[param_y]

    def _scaled(key: str, base_v: Any, mult: float) -> int | float:
        raw = float(base_v) * mult
        if key in int_keys or isinstance(base_v, int):
            return max(2, int(round(raw)))
        return round(raw, 2)

    x_vals = list(dict.fromkeys(_scaled(param_x, base_x, m) for m in multipliers))
    y_vals = list(dict.fromkeys(_scaled(param_y, base_y, m) for m in multipliers))

    z_matrix: list[list[float | None]] = []
    for yv in y_vals:
        row: list[float | None] = []
        for xv in x_vals:
            trial = dict(base_params)
            trial[param_x] = xv
            trial[param_y] = yv
            try:
                res = run_cached_backtest(
                    engine,
                    bars_by_symbol,
                    strategy_cls,
                    trial,
                    allow_short=allow_short,
                    cache=cache,
                )
                sr = sharpe_ratio(
                    res.equity_curve["returns"],
                    engine.profile.periods_per_year,
                    engine.profile.risk_free_rate_annual,
                )
                row.append(sr)
            except ValueError:
                row.append(None)
        z_matrix.append(row)

    return {
        "param_x": param_x,
        "param_y": param_y,
        "x_values": [float(v) for v in x_vals],
        "y_values": [float(v) for v in y_vals],
        "z": z_matrix,
    }


def build_param_returns_matrix(
    bars_by_symbol: dict[str, pd.DataFrame],
    engine: NautilusBacktestEngine,
    strategy_cls: type[Any],
    param_grid: list[dict[str, Any]],
    *,
    allow_short: bool = True,
    cache: dict[str, BacktestResult] | None = None,
) -> pd.DataFrame:
    """Ejecuta una grilla pequena de parametros y devuelve matriz (T, K) para CSCV/PBO."""
    cols: dict[str, pd.Series] = {}
    for idx, params in enumerate(param_grid):
        try:
            res = run_cached_backtest(
                engine,
                bars_by_symbol,
                strategy_cls,
                params,
                allow_short=allow_short,
                cache=cache,
            )
            cols[f"cfg_{idx}"] = res.equity_curve["returns"]
        except ValueError:
            continue
    return pd.DataFrame(cols).dropna()
