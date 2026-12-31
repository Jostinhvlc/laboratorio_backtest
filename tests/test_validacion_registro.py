"""Tests de Capa 4 y reportes: falsificacion, registry N_trials, Holdout guard y graficos."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from laboratorio.config import load_experiment_config, load_market_profile
from laboratorio.estrategias.cruce_medias import CruceMediasStrategy
from laboratorio.ingesta.sintetica import generate_multi_asset_dataset
from laboratorio.motor import NautilusBacktestEngine as BacktestEngine
from laboratorio.pipeline import run_experiment
from laboratorio.registro.tracker import ExperimentRegistry, HoldoutAlreadyUsedError
from laboratorio.validacion.pruebas import (
    coin_toss_test,
    cscv_pbo,
    data_quality_diagnostics,
    deflated_sharpe_ratio,
    gmm_regime_stress_test,
    monte_carlo_sequence_test,
    parameter_heatmap_2d,
    parameter_sensitivity_test,
    purged_walk_forward,
    silent_failure_test,
)


def test_registry_counts_trials_and_blocks_repeat_holdout(tmp_path: Path) -> None:
    reg = ExperimentRegistry(tmp_path / "registry.sqlite")
    reg.record_run(
        exp_id="e1",
        experiment_name="exp_a",
        strategy_name="s1",
        phase="dev",
        git_commit="abc",
        data_sha256="h1",
        random_seed=42,
        params={"k": 1},
        sharpe=0.5,
        total_return=0.1,
        max_drawdown=-0.1,
        n_trades=20,
        verdict="FAIL",
        output_dir=str(tmp_path),
    )
    reg.record_run(
        exp_id="e2",
        experiment_name="exp_a",
        strategy_name="s1",
        phase="holdout",
        git_commit="abc",
        data_sha256="h2",
        random_seed=42,
        params={"k": 1},
        sharpe=0.8,
        total_return=0.15,
        max_drawdown=-0.08,
        n_trades=12,
        verdict="PASS",
        output_dir=str(tmp_path),
    )
    assert reg.count_trials("s1") == 2
    assert reg.has_holdout_run("exp_a") is True

    with pytest.raises(HoldoutAlreadyUsedError):
        reg.record_run(
            exp_id="e3",
            experiment_name="exp_a",
            strategy_name="s1",
            phase="holdout",
            git_commit="abc",
            data_sha256="h2",
            random_seed=42,
            params={"k": 1},
            sharpe=0.9,
            total_return=0.2,
            max_drawdown=-0.07,
            n_trades=12,
            verdict="PASS",
            output_dir=str(tmp_path),
        )


def test_validation_modules_and_bounds() -> None:
    profile = load_market_profile("cripto")
    bars = generate_multi_asset_dataset(["A", "B"], n_bars=400, seed=9, regime_switch=True)
    eng = BacktestEngine(profile, initial_capital=50_000.0, max_positions=2)
    strat = CruceMediasStrategy(params={"fast_window": 10, "slow_window": 30})
    res = eng.run(bars, strategy=strat)

    ct1 = coin_toss_test(bars, res, profile, n_simulations=150, seed=7)
    ct2 = coin_toss_test(bars, res, profile, n_simulations=150, seed=7)
    assert ct1["p_value"] == ct2["p_value"]
    assert 0.0 < ct1["p_value"] <= 1.0

    mc = monte_carlo_sequence_test(res.equity_curve["returns"], n_simulations=200, seed=7)
    assert mc["mdd_p99"] <= mc["mdd_p95"] <= mc["mdd_p50"] <= 0.0

    sf = silent_failure_test(res.trades, 50_000.0, n_repeats=50, seed=7)
    assert "drop_10pct" in sf["results"]

    wf = purged_walk_forward(
        bars, eng, CruceMediasStrategy, {"fast_window": 10, "slow_window": 30}, n_splits=4
    )
    assert wf["n_windows"] >= 2

    rng = np.random.default_rng(1)
    pbo = cscv_pbo(rng.normal(0.0, 0.01, size=(160, 6)), n_slices=8)
    assert 0.0 <= pbo["pbo"] <= 1.0

    dsr_1 = deflated_sharpe_ratio(1.0, 400, n_trials=1)
    dsr_50 = deflated_sharpe_ratio(1.0, 400, n_trials=50)
    assert 0.0 <= dsr_50["dsr"] <= dsr_1["dsr"] <= 1.0


def test_gmm_regimes_data_quality_and_cache_equivalence() -> None:
    profile = load_market_profile("cripto")
    bars = generate_multi_asset_dataset(["A", "B"], n_bars=500, seed=9, preset="regime")
    eng = BacktestEngine(profile, initial_capital=50_000.0, max_positions=2)
    params = {"fast_window": 10, "slow_window": 30}
    strat = CruceMediasStrategy(params=params)
    res = eng.run(bars, strategy=strat)

    gmm = gmm_regime_stress_test(
        res.equity_curve["returns"],
        bars["A"]["close"],
        periods_per_year=profile.periods_per_year,
        seed=42,
    )
    assert gmm["available"] is True
    assert gmm["regimes"]
    assert sum(v["share_pct"] for v in gmm["regimes"].values()) == pytest.approx(100.0, abs=0.5)
    assert all(v["bars"] >= 1 for v in gmm["regimes"].values())

    dq = data_quality_diagnostics(
        bars["A"], symbol="A", periods_per_year=profile.periods_per_year, seed=42
    )
    assert dq["available"] is True
    assert 0.0 <= dq["adf_returns_pvalue"] <= 1.0
    assert 0.0 <= dq["ljung_box_pvalue"] <= 1.0
    assert 0.0 <= dq["jarque_bera_pvalue"] <= 1.0
    assert dq["isolation_forest_used"] is True
    assert dq["n_outliers_if"] >= 1
    assert dq["outlier_share_pct"] > 0.0

    # Cache por corrida: mismos resultados que sin cache y reutiliza el dict
    plain = parameter_sensitivity_test(bars, eng, CruceMediasStrategy, params, allow_short=True)
    cache: dict = {}
    cached_1 = parameter_sensitivity_test(
        bars, eng, CruceMediasStrategy, params, allow_short=True, cache=cache
    )
    n_cached = len(cache)
    cached_2 = parameter_sensitivity_test(
        bars, eng, CruceMediasStrategy, params, allow_short=True, cache=cache
    )
    assert cached_1 == plain == cached_2
    assert len(cache) == n_cached > 0

    hm_plain = parameter_heatmap_2d(
        bars,
        eng,
        CruceMediasStrategy,
        params,
        "fast_window",
        "slow_window",
        allow_short=True,
        multipliers=(0.8, 1.0, 1.2),
    )
    hm_cached = parameter_heatmap_2d(
        bars,
        eng,
        CruceMediasStrategy,
        params,
        "fast_window",
        "slow_window",
        allow_short=True,
        multipliers=(0.8, 1.0, 1.2),
        cache=cache,
    )
    assert hm_cached == hm_plain


def test_hash_bars_detects_open_changes() -> None:
    from laboratorio.pipeline import _hash_bars_dict

    bars = generate_multi_asset_dataset(["A", "B"], n_bars=120, seed=1)
    h0 = _hash_bars_dict(bars)
    assert len(h0) == 64
    changed = {k: v.copy() for k, v in bars.items()}
    col = changed["B"].columns.get_loc("open")
    changed["B"].iloc[10, col] *= 1.01
    assert _hash_bars_dict(changed) != h0
    # Determinista e insensible al orden de insercion de simbolos
    assert _hash_bars_dict({"B": bars["B"], "A": bars["A"]}) == h0


def test_end_to_end_pipeline_generates_charts_and_registry(tmp_path: Path) -> None:
    cfg = load_experiment_config(
        Path("configuracion/experimentos/demo_cruce_medias.yaml")
    ).model_copy(
        update={
            "coin_toss_simulations": 200,
            "monte_carlo_simulations": 200,
            "walk_forward_splits": 3,
        }
    )
    profile = load_market_profile(cfg.market_profile)
    bars = generate_multi_asset_dataset(cfg.symbols, n_bars=420, seed=42, regime_switch=True)

    out = run_experiment(cfg, bars, profile=profile, root_dir=tmp_path)
    exp_dir = Path(out["exp_dir"])
    assert (exp_dir / "manifest.json").exists()
    assert (exp_dir / "metricas.json").exists()
    assert (exp_dir / "validacion.json").exists()
    assert (exp_dir / "equity.parquet").exists()
    assert (tmp_path / "resultados" / "registry.sqlite").exists()
    # Verificar que se crearon los graficos core
    for key in (
        "equity_drawdown",
        "retornos_vs_benchmark",
        "histograma_var",
        "scatter_beta",
        "walk_forward_oos",
        "sensibilidad_parametros",
        "coin_toss",
        "monte_carlo_mdd",
        "heatmap_sensibilidad",
        "perfil_metricas",
    ):
        assert key in out["charts"]
        assert Path(out["charts"][key]).exists()

    # El reporte HTML es chart-first: sin tablas de metricas en texto plano
    from laboratorio.reportes.graficos import export_html_report

    html = export_html_report(exp_dir)
    assert "Métricas principales" not in html
    assert "<table" not in html
    assert html.count("<figure>") >= 9
    assert "Perfil de métricas" in html
