"""Tests de Capa 5a: anualizacion dinamica, Alpha/Beta OLS, MDD y bootstrap CI."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from laboratorio.metricas.calculo import (
    bootstrap_metric_ci,
    calendar_breakdown,
    compute_benchmark_metrics,
    compute_max_drawdown_stats,
    cornish_fisher_var,
    downside_deviation,
    drawdown_episodes,
    gain_to_pain_ratio,
    hac_mean_t_stat,
    kelly_criterion,
    probabilistic_sharpe_ratio,
    sharpe_ratio,
    system_quality_number,
    tail_ratio,
    trimmed_cagr,
    ulcer_index,
)


def test_ols_alpha_beta_recovery() -> None:
    rng = np.random.default_rng(7)
    idx = pd.date_range("2023-01-01", periods=400, freq="1D", tz="UTC")
    bench = pd.Series(rng.normal(0.0003, 0.01, size=400), index=idx)
    strat = pd.Series(0.0005 + 1.5 * bench + rng.normal(0.0, 0.001, size=400), index=idx)

    bm = compute_benchmark_metrics(strat, bench, periods_per_year=252, risk_free_rate_annual=0.0)
    assert bm["beta"] == pytest.approx(1.5, abs=0.05)
    assert bm["alpha_annual"] == pytest.approx(0.0005 * 252, abs=0.03)
    assert bm["r_squared"] > 0.95


def test_mdd_and_duration() -> None:
    eq = pd.Series([100.0, 120.0, 90.0, 96.0, 110.0, 125.0])
    stats = compute_max_drawdown_stats(eq)
    assert stats["max_drawdown_pct"] == pytest.approx(-0.25)
    assert stats["max_drawdown_abs"] == pytest.approx(-30.0)
    assert stats["max_drawdown_duration_bars"] == 3.0


def test_sharpe_scaling_with_periods_per_year() -> None:
    rng = np.random.default_rng(3)
    rets = rng.normal(0.001, 0.01, size=300)
    sr_252 = sharpe_ratio(rets, periods_per_year=252)
    sr_365 = sharpe_ratio(rets, periods_per_year=365)
    assert sr_365 / sr_252 == pytest.approx(np.sqrt(365 / 252), rel=1e-6)


def test_bootstrap_ci_contains_point() -> None:
    rng = np.random.default_rng(42)
    rets = rng.normal(0.001, 0.01, size=200)
    ci = bootstrap_metric_ci(rets, lambda x: sharpe_ratio(x, 252), n_bootstrap=200, seed=42)
    assert ci["low"] <= ci["point"] <= ci["high"]


def test_probabilistic_sharpe_and_min_track_record() -> None:
    strong = probabilistic_sharpe_ratio(2.0, 1000, periods_per_year=252)
    weak = probabilistic_sharpe_ratio(0.1, 100, periods_per_year=252)
    negative = probabilistic_sharpe_ratio(-1.0, 500, periods_per_year=252)
    assert strong["psr"] > 0.99
    assert strong["min_track_record_length_bars"] is not None
    assert strong["min_track_record_length_bars"] > 0
    assert weak["psr"] < 0.75
    assert weak["min_track_record_length_bars"] is not None
    assert weak["min_track_record_length_bars"] > 1000.0
    assert negative["psr"] < 0.5
    assert negative["min_track_record_length_bars"] is None
    # Mas colas gruesas (kurtosis mayor) reducen la confianza en el mismo Sharpe
    fat = probabilistic_sharpe_ratio(1.0, 300, skewness=-0.5, kurtosis=9.0)
    normal = probabilistic_sharpe_ratio(1.0, 300, skewness=0.0, kurtosis=3.0)
    assert fat["psr"] < normal["psr"]


def test_hac_pvalues_and_aligned_bars_in_benchmark_metrics() -> None:
    rng = np.random.default_rng(11)
    idx = pd.date_range("2022-01-01", periods=500, freq="1D", tz="UTC")
    bench = pd.Series(rng.normal(0.0002, 0.01, size=500), index=idx)
    # Autocorrelacion serial en la estrategia para justificar errores HAC
    eps = rng.normal(0.0, 0.002, size=500)
    strat_vals = 0.0004 + 1.2 * bench.to_numpy()
    for i in range(1, 500):
        strat_vals[i] += 0.25 * eps[i - 1] + eps[i]
    strat = pd.Series(strat_vals, index=idx)
    bm = compute_benchmark_metrics(strat, bench, periods_per_year=365)
    assert bm["aligned_bars"] == 500.0
    assert bm["hac_maxlags"] >= 1.0
    assert 0.0 <= bm["alpha_hac_pvalue"] <= 1.0
    assert 0.0 <= bm["beta_hac_pvalue"] <= 1.0
    assert bm["beta"] == pytest.approx(1.2, abs=0.15)

    short = compute_benchmark_metrics(strat.iloc[:3], bench.iloc[:3], periods_per_year=365)
    assert short["aligned_bars"] == 3.0
    assert short["alpha_hac_pvalue"] == 1.0


def test_benchmark_capture_batting_and_active_return() -> None:
    idx = pd.date_range("2022-01-01", periods=360, freq="1D", tz="UTC")
    b = np.tile(np.array([0.01, -0.01, 0.02, -0.02]), 90)
    bench = pd.Series(b, index=idx)
    # Captura 200% al alza y 50% a la baja con sesgo positivo: bate al benchmark en todas las barras
    s = np.where(b > 0, 2.0 * b, 0.5 * b) + 0.0005
    strat = pd.Series(s, index=idx)
    bm = compute_benchmark_metrics(strat, bench, periods_per_year=252, risk_free_rate_annual=0.0)
    assert bm["upside_capture_pct"] == pytest.approx(200.0 + 2.5, abs=1.0)
    assert bm["downside_capture_pct"] == pytest.approx(50.0 - 2.5, abs=1.0)
    assert bm["capture_ratio"] > 3.0
    assert bm["batting_average_pct"] == pytest.approx(100.0, abs=0.5)
    assert bm["active_return_annual"] > 0.0
    assert bm["beat_rate_12m_pct"] is not None
    assert bm["alpha_hac_tstat"] >= 0.0


def test_tail_path_trade_and_trimmed_helpers() -> None:
    eq = pd.Series([100.0, 120.0, 90.0, 96.0, 110.0, 125.0, 100.0, 130.0])
    dd = ulcer_index(eq)
    assert dd["ulcer_index_pct"] > 0.0 and dd["pain_index_pct"] > 0.0
    episodes = drawdown_episodes(eq, top_n=5)
    assert len(episodes) == 2
    assert episodes[0]["depth_pct"] == pytest.approx(-0.25)
    assert episodes[0]["start"] == "1"
    down_dev = downside_deviation(np.array([-0.02, 0.03, -0.01]), 252)
    assert down_dev > 0.0
    assert tail_ratio(np.array([-0.05, -0.04, -0.01, 0.01, 0.02, 0.08, 0.09])) is not None
    assert gain_to_pain_ratio(np.array([0.02, -0.01, 0.03])) == pytest.approx(4.0)
    assert kelly_criterion(0.6, 2.0) == pytest.approx(0.4)
    assert system_quality_number([0.02, -0.01, 0.03, 0.01]) > 0.0

    rng = np.random.default_rng(5)
    rets = rng.normal(0.001, 0.01, size=400)
    rets[0] = 0.25
    base = trimmed_cagr(rets, 252, trim_frac=0.01, side="top")
    plain = float(np.prod(1 + rets) ** (252 / 400) - 1.0)
    assert base is not None and base < plain
    full = trimmed_cagr(rets, 252, trim_frac=0.01, side="both")
    assert full is not None and full > base  # recortar también la cola inferior recupera CAGR
    bottom = trimmed_cagr(rets, 252, trim_frac=0.01, side="bottom")
    assert bottom is not None and bottom > plain
    hac = hac_mean_t_stat(rets)
    assert hac["hac_mean_t_stat"] > 0.0 and hac["hac_mean_maxlags"] >= 1.0
    assert cornish_fisher_var(rets[:100]) == {"var_cf_95": None, "var_cf_99": None}
    cf = cornish_fisher_var(rets)
    assert cf["var_cf_95"] is not None and cf["var_cf_99"] is not None
    assert cf["var_cf_99"] < cf["var_cf_95"]
    cal = calendar_breakdown(pd.Series(rets, index=pd.date_range("2021-01-01", periods=400, freq="1D", tz="UTC")))
    assert len(cal["yearly"]) == 2
    assert cal["monthly_summary"]["n_months"] >= 12


def test_compute_all_metrics_exposes_extended_suite() -> None:
    from laboratorio.config import load_market_profile
    from laboratorio.ingesta.sintetica import generate_multi_asset_dataset
    from laboratorio.estrategias.cruce_medias import CruceMediasStrategy
    from laboratorio.metricas.calculo import compute_all_metrics
    from laboratorio.motor.backtester import BacktestEngine

    bars = generate_multi_asset_dataset(["AAA", "BBB"], n_bars=320, seed=21)
    eng = BacktestEngine(load_market_profile("cripto"), initial_capital=100_000.0, max_positions=2)
    res = eng.run(bars, strategy=CruceMediasStrategy())
    bm_rets = bars["AAA"]["close"].pct_change().reindex(res.equity_curve.index).fillna(0.0)
    metrics = compute_all_metrics(
        res,
        periods_per_year=365,
        benchmark_returns=bm_rets,
        n_bootstrap=120,
        seed=7,
    )
    for section in (
        "performance",
        "risk",
        "risk_adjusted",
        "distribution_and_trades",
        "costs_and_structure",
        "benchmark",
        "calendar",
    ):
        assert section in metrics
    assert "cagr_trimmed_top1" in metrics["performance"]
    assert "hac_mean_t_stat" in metrics["performance"]
    assert "martin_ratio" in metrics["risk_adjusted"]
    assert "ulcer_index_pct" in metrics["risk"]
    assert "top_drawdowns" in metrics["risk"]
    assert "top_5pct_pnl_share" in metrics["distribution_and_trades"]
    assert "upside_capture_pct" in metrics["benchmark"]
    assert "batting_average_pct" in metrics["benchmark"]
    assert metrics["risk_adjusted"]["sharpe_ci_95_low"] <= metrics["risk_adjusted"]["sharpe_ci_95_high"]
    assert metrics["risk_adjusted"]["sortino_ci_95_low"] <= metrics["risk_adjusted"]["sortino_ci_95_high"]
