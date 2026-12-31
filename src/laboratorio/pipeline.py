"""Orquestador completo del laboratorio (pre-registro -> dev -> ruptura -> registro -> reporte)."""

from __future__ import annotations

import argparse
import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from laboratorio.config import (
    current_git_commit,
    find_project_root,
    load_experiment_config,
    load_live_config_from_env,
    load_market_profile,
)
from laboratorio.estrategias import STRATEGY_REGISTRY, STRATEGY_SCHEMAS
from laboratorio.ingesta.loader import ingest_file, load_processed_parquet
from laboratorio.ingesta.sintetica import generate_multi_asset_dataset
from laboratorio.metricas.calculo import compute_all_metrics
from laboratorio.motor import NautilusBacktestEngine as BacktestEngine
from laboratorio.registro.tracker import ExperimentRegistry, HoldoutAlreadyUsedError
from laboratorio.reportes.graficos import save_experiment_bundle
from laboratorio.schemas import ExperimentConfig, MarketProfile
from laboratorio.validacion.pruebas import (
    backtest_cache_key,
    build_param_returns_matrix,
    coin_toss_test,
    cscv_pbo,
    data_quality_diagnostics,
    deflated_sharpe_ratio,
    friction_stress_test,
    gmm_regime_stress_test,
    monte_carlo_sequence_test,
    outlier_dependence_test,
    parameter_heatmap_2d,
    parameter_sensitivity_test,
    purged_walk_forward,
    regime_stress_test,
    silent_failure_test,
    split_dev_holdout,
    timing_latency_test,
)


def _hash_bars_dict(bars_by_symbol: dict[str, pd.DataFrame]) -> str:
    """SHA-256 determinista de todo el contenido OHLCV (columnas, indice y valores)."""
    digest = hashlib.sha256()
    cols = ["open", "high", "low", "close", "volume"]
    for sym in sorted(bars_by_symbol):
        digest.update(sym.encode("utf-8"))
        df = bars_by_symbol[sym]
        present = [c for c in cols if c in df.columns]
        sub = df[present].astype(float)
        digest.update("|".join(present).encode("utf-8"))
        idx_hash = pd.util.hash_pandas_object(df.index, index=False).to_numpy(dtype=np.uint64)
        digest.update(idx_hash.tobytes())
        val_hash = pd.util.hash_pandas_object(sub, index=False).to_numpy(dtype=np.uint64)
        digest.update(val_hash.tobytes())
    return digest.hexdigest()


def run_experiment(
    config: ExperimentConfig,
    bars_by_symbol: dict[str, pd.DataFrame],
    profile: MarketProfile | None = None,
    *,
    root_dir: str | Path | None = None,
    evaluate_holdout: bool = False,
    data_source: str = "local",
) -> dict[str, Any]:
    """Ejecuta un experimento completo de validacion y lo persiste en resultados/."""
    root = Path(root_dir) if root_dir else find_project_root()
    market = profile or load_market_profile(config.market_profile, root=root)
    strategy_cls = STRATEGY_REGISTRY[config.strategy_name]

    registry_path = root / "resultados" / "registry.sqlite"
    registry = ExperimentRegistry(registry_path)

    dev_bars, holdout_bars, split_ts = split_dev_holdout(
        bars_by_symbol, holdout_fraction=config.holdout_fraction
    )
    active_bars = holdout_bars if evaluate_holdout else dev_bars
    phase = "holdout" if evaluate_holdout else "dev"

    if phase == "holdout" and registry.has_holdout_run(config.experiment_name):
        raise HoldoutAlreadyUsedError(
            f"El Holdout Vault de '{config.experiment_name}' ya fue usado. "
            "No se permite re-evaluacion."
        )

    engine = BacktestEngine(
        market,
        initial_capital=config.initial_capital,
        sizing_mode=config.sizing_mode,
        risk_fraction_per_trade=config.risk_fraction_per_trade,
        max_positions=config.max_positions,
        max_gross_leverage=config.max_gross_leverage,
    )
    strategy = strategy_cls(params=config.strategy_params, allow_short=config.allow_short)
    result = engine.run(active_bars, strategy=strategy)
    # Cache por corrida: el punto base ya ejecutado se reutiliza en sensibilidad/heatmap/PBO
    cache: dict[str, Any] = {
        backtest_cache_key(
            engine, active_bars, strategy_cls, config.strategy_params, config.allow_short
        ): result
    }

    bench_sym = config.benchmark_symbol
    bench_close = active_bars[bench_sym]["close"] if bench_sym in active_bars else None
    bench_returns = bench_close.pct_change().fillna(0.0) if bench_close is not None else None

    metrics = compute_all_metrics(
        result,
        periods_per_year=market.periods_per_year,
        risk_free_rate_annual=market.risk_free_rate_annual,
        benchmark_returns=bench_returns,
        n_bootstrap=300,
        seed=config.random_seed,
    )

    # Registrar primero el intento para actualizar N_trials real
    ts_tag = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    short_id = uuid.uuid4().hex[:6]
    exp_id = f"exp_{ts_tag}_{short_id}"
    exp_dir = root / "resultados" / exp_id
    data_hash = _hash_bars_dict(active_bars)
    git_commit = current_git_commit(root)

    validation: dict[str, Any] = {}
    if phase == "dev":
        ct = coin_toss_test(
            active_bars,
            result,
            market,
            allow_short=config.allow_short,
            n_simulations=config.coin_toss_simulations,
            seed=config.random_seed,
        )
        sens = parameter_sensitivity_test(
            active_bars,
            engine,
            strategy_cls,
            config.strategy_params,
            allow_short=config.allow_short,
            cache=cache,
        )
        timing = timing_latency_test(
            active_bars,
            market,
            strategy_cls,
            config.strategy_params,
            initial_capital=config.initial_capital,
            sizing_mode=config.sizing_mode,
            risk_fraction_per_trade=config.risk_fraction_per_trade,
            max_positions=config.max_positions,
            max_gross_leverage=config.max_gross_leverage,
            allow_short=config.allow_short,
        )
        sf = silent_failure_test(
            result.trades, config.initial_capital, seed=config.random_seed
        )
        mc = monte_carlo_sequence_test(
            result.equity_curve["returns"],
            n_simulations=config.monte_carlo_simulations,
            seed=config.random_seed,
        )
        wf = purged_walk_forward(
            active_bars,
            engine,
            strategy_cls,
            config.strategy_params,
            allow_short=config.allow_short,
            n_splits=config.walk_forward_splits,
            purge_bars=config.purge_bars,
            embargo_bars=config.embargo_bars,
        )
        fric = friction_stress_test(
            active_bars,
            market,
            strategy,
            factor=2.0,
            initial_capital=config.initial_capital,
            sizing_mode=config.sizing_mode,
            risk_fraction_per_trade=config.risk_fraction_per_trade,
            max_positions=config.max_positions,
            max_gross_leverage=config.max_gross_leverage,
        )
        outliers = outlier_dependence_test(result.trades, config.initial_capital)

        # Grilla compacta dinamica segun los ejes de la estrategia para PBO (CSCV) y heatmap 2D
        schema = STRATEGY_SCHEMAS.get(config.strategy_name, {})
        ax_x, ax_y = schema.get("heatmap_axes", ("fast_window", "slow_window"))
        int_keys = {
            p["key"] for p in schema.get("params", []) if p.get("type") == "int"
        } or {"fast_window", "slow_window", "atr_window", "entry_window", "exit_window"}

        heatmap = parameter_heatmap_2d(
            active_bars,
            engine,
            strategy_cls,
            config.strategy_params,
            ax_x,
            ax_y,
            allow_short=config.allow_short,
            multipliers=(0.8, 0.9, 1.0, 1.1, 1.2),
            integer_params=int_keys,
            cache=cache,
        )

        p_grid: list[dict[str, Any]] = []
        if ax_x in config.strategy_params and ax_y in config.strategy_params:
            bx = float(config.strategy_params[ax_x])
            by = float(config.strategy_params[ax_y])
            for mx in (0.8, 1.0, 1.2):
                for my in (0.8, 1.0, 1.2):
                    vx: int | float = max(2, int(round(bx * mx))) if ax_x in int_keys else bx * mx
                    vy: int | float = max(2, int(round(by * my))) if ax_y in int_keys else by * my
                    p_grid.append({**config.strategy_params, ax_x: vx, ax_y: vy})
        else:
            p_grid = [dict(config.strategy_params)]

        ret_matrix = build_param_returns_matrix(
            active_bars,
            engine,
            strategy_cls,
            p_grid,
            allow_short=config.allow_short,
            cache=cache,
        )
        pbo_res = (
            cscv_pbo(ret_matrix, n_slices=8)
            if ret_matrix.shape[1] >= 2 and ret_matrix.shape[0] >= 40
            else {"pbo": 1.0, "n_combinations": 0, "n_configs": int(ret_matrix.shape[1])}
        )

        # DSR conectado al numero acumulado de intentos reales
        n_trials_total = registry.count_trials(config.strategy_name) + 1
        hist_srs = registry.get_trial_sharpes(config.strategy_name) + [
            metrics["risk_adjusted"]["sharpe"]
        ]
        sr_std = float(np.std(hist_srs, ddof=1)) if len(hist_srs) >= 2 else None
        dsr_res = deflated_sharpe_ratio(
            metrics["risk_adjusted"]["sharpe"],
            len(result.equity_curve),
            skewness=metrics["distribution_and_trades"]["skewness"],
            kurtosis=metrics["distribution_and_trades"]["kurtosis"],
            n_trials=n_trials_total,
            periods_per_year=market.periods_per_year,
            sr_std_trials_annual=sr_std,
        )

        regimes = (
            regime_stress_test(
                result.equity_curve["returns"],
                bench_close,
                periods_per_year=market.periods_per_year,
                risk_free_rate_annual=market.risk_free_rate_annual,
            )
            if bench_close is not None
            else {}
        )
        regimes_gmm = (
            gmm_regime_stress_test(
                result.equity_curve["returns"],
                bench_close,
                periods_per_year=market.periods_per_year,
                risk_free_rate_annual=market.risk_free_rate_annual,
                seed=config.random_seed,
            )
            if bench_close is not None
            else {"available": False, "reason": "Sin benchmark."}
        )
        quality = {
            sym: data_quality_diagnostics(
                df,
                symbol=sym,
                periods_per_year=market.periods_per_year,
                seed=config.random_seed,
            )
            for sym, df in active_bars.items()
        }

        validation = {
            "coin_toss": ct,
            "parameter_sensitivity": sens,
            "heatmap_2d": heatmap,
            "timing_latency": timing,
            "silent_failure": sf,
            "monte_carlo": mc,
            "walk_forward": wf,
            "pbo": pbo_res,
            "dsr": dsr_res,
            "regimes": regimes,
            "regimes_gmm": regimes_gmm,
            "data_quality": quality,
            "friction_2x": fric,
            "outliers": outliers,
        }

    # Veredicto automatico segun criterios pre-registrados
    crit = config.pass_fail_criteria
    checks = {
        "min_trades": metrics["distribution_and_trades"]["n_trades"] >= crit.min_trades,
        "max_drawdown": abs(metrics["risk"]["max_drawdown_pct"]) <= crit.max_drawdown_limit,
    }
    if phase == "dev":
        checks.update(
            {
                "coin_toss_p95": validation["coin_toss"]["percentile_rank"]
                >= crit.min_coin_toss_percentile,
                "pbo_limit": validation["pbo"]["pbo"] <= crit.max_pbo,
                "dsr_limit": validation["dsr"]["dsr"] >= crit.min_dsr,
                "wf_ratio": validation["walk_forward"]["oos_is_ratio"] >= crit.min_wf_oos_is_ratio,
                "friction_2x": (
                    validation["friction_2x"]["survives"]
                    if crit.must_survive_2x_friction
                    else True
                ),
            }
        )
    passed = all(checks.values())
    verdict = "PASS" if passed else "FAIL"

    trial_id = registry.record_run(
        exp_id=exp_id,
        experiment_name=config.experiment_name,
        strategy_name=config.strategy_name,
        phase=phase,
        git_commit=git_commit,
        data_sha256=data_hash,
        random_seed=config.random_seed,
        params=config.strategy_params,
        sharpe=metrics["risk_adjusted"]["sharpe"],
        total_return=metrics["performance"]["total_return"],
        max_drawdown=metrics["risk"]["max_drawdown_pct"],
        n_trades=metrics["distribution_and_trades"]["n_trades"],
        verdict=verdict,
        output_dir=str(exp_dir),
    )

    manifest = {
        "exp_id": exp_id,
        "trial_id": trial_id,
        "n_trials_strategy": registry.count_trials(config.strategy_name),
        "phase": phase,
        "holdout_split_utc": split_ts.isoformat(),
        "git_commit": git_commit,
        "data_sha256": data_hash,
        "data_source": data_source,
        "random_seed": config.random_seed,
        "includes_delisted": market.includes_delisted,
        "survivorship_warning": not market.includes_delisted,
        "checks": checks,
        "verdict": verdict,
    }

    charts = save_experiment_bundle(
        exp_dir,
        config=config,
        manifest=manifest,
        result=result,
        metrics=metrics,
        validation=validation,
        benchmark_returns=bench_returns,
    )

    return {
        "exp_id": exp_id,
        "exp_dir": str(exp_dir),
        "verdict": verdict,
        "checks": checks,
        "data_source": data_source,
        "metrics": metrics,
        "validation": validation,
        "charts": {k: str(v) for k, v in charts.items()},
    }


def _load_real_bars(
    symbols: list[str],
    benchmark_symbol: str | None,
    root: Path,
    *,
    profile: MarketProfile | None = None,
    seed: int = 42,
    n_bars: int | None = None,
    preset: str | None = None,
) -> tuple[dict[str, pd.DataFrame], str]:
    """Carga datos procesados locales; si faltan, genera un dataset sintetico equivalente.

    Devuelve ``(bars, source)`` con ``source`` en {"local", "synthetic_fallback"}.
    """
    proc_dir = root / "datos" / "procesado"
    required = list(dict.fromkeys([*symbols, *([benchmark_symbol] if benchmark_symbol else [])]))
    missing: list[str] = []
    bars: dict[str, pd.DataFrame] = {}
    for sym in required:
        parquet_path = proc_dir / f"{sym}.parquet"
        if not parquet_path.exists():
            missing.append(sym)
            continue
        bars[sym] = load_processed_parquet(parquet_path)
    if missing:
        if profile is None:
            profile = load_market_profile("cripto", root=root)
        n = n_bars if n_bars is not None else 900
        bars = generate_multi_asset_dataset(
            required,
            n_bars=n,
            periods_per_year=profile.periods_per_year,
            seed=seed,
            preset=preset or "regime",
            profile=profile,
        )
        return bars, "synthetic_fallback"
    return bars, "local"


def _print_summary(out: dict[str, Any]) -> None:
    perf = out["metrics"]["performance"]
    risk = out["metrics"]["risk"]
    ra = out["metrics"]["risk_adjusted"]
    dt = out["metrics"]["distribution_and_trades"]
    print(f"Experimento:   {out['exp_id']}")
    print(f"Veredicto:     {out['verdict']}")
    print(f"Retorno total: {perf['total_return'] * 100:.2f}% | CAGR: {perf['cagr'] * 100:.2f}%")
    print(
        f"Sharpe:        {ra['sharpe']:.2f} "
        f"(IC95%: [{ra['sharpe_ci_95_low']:.2f}, {ra['sharpe_ci_95_high']:.2f}])"
    )
    print(f"Max Drawdown:  {risk['max_drawdown_pct'] * 100:.2f}% | Trades: {dt['n_trades']}")
    if "coin_toss" in out["validation"]:
        ct = out["validation"]["coin_toss"]
        print(
            f"Coin toss:     percentil {ct['percentile_rank']:.1f}% "
            f"(p={ct['p_value']:.3f}, n={ct['n_simulations']})"
        )
    print(f"Checks:        {out['checks']}")
    print(f"Resultados:    {out['exp_dir']}")
    print(f"Graficos:      {Path(out['exp_dir']) / 'graficos'} ({len(out['charts'])} PNG)")


def _run_live_paper(args: argparse.Namespace, root: Path) -> None:
    """Ejecuta el motor en modo paper o live conectado a un venue."""
    # Import diferido: el modo live requiere nautilus_trader (extra "nautilus").
    from laboratorio.motor.live_engine import NautilusLiveEngine

    mode = "live" if args.live else "paper"
    venue = args.venue

    print(f"Iniciando motor en modo {mode.upper()} con venue {venue}...")
    print("Cargando configuración desde variables de entorno...")

    live_config = load_live_config_from_env()
    live_config.mode = mode  # type: ignore[assignment]
    live_config.venue = venue

    if not live_config.enabled:
        print("Error: modo live/paper no habilitado en la configuración.")
        return

    print(f"Venue: {live_config.venue} ({live_config.venue_type})")
    print(f"Capital inicial: {live_config.initial_capital:.2f} {live_config.base_currency}")
    print(f"Posiciones máximas: {live_config.max_positions}")
    print(f"Apalancamiento bruto máximo: {live_config.max_gross_leverage}x")

    engine = NautilusLiveEngine(live_config)

    try:
        # Por defecto suscribirse a algunos símbolos comunes si no se especifican
        symbols = ["AAPL", "MSFT", "BTCUSD", "ETHUSD"]
        print(f"Conectando a {venue} con símbolos: {symbols}")
        engine.connect(symbols)

        print(f"Conectado exitosamente al venue {venue} (modo={mode}).")
        print("Presiona Ctrl+C para desconectar.")

        # Mantener la conexión activa
        import time

        while engine.is_connected:
            time.sleep(1)

            positions = engine.get_positions()
            if positions:
                print(f"Posiciones abiertas: {len(positions)}")

    except KeyboardInterrupt:
        print("\nDesconectando...")
    finally:
        engine.disconnect()
        print("Desconectado del venue.")


def _run_live_strategy(args: argparse.Namespace, root: Path) -> None:
    """Ejecuta una estrategia del laboratorio en modo live/paper."""
    # Import diferido: el modo live requiere nautilus_trader (extra "nautilus").
    from laboratorio.motor.live_strategy_runner import run_live_strategy

    mode = "live" if args.live else "paper"
    venue = args.venue

    print(f"Iniciando estrategia en modo {mode.upper()} con venue {venue}...")
    print("Cargando configuración desde variables de entorno...")

    live_config = load_live_config_from_env()
    live_config.mode = mode  # type: ignore[assignment]
    live_config.venue = venue

    if not live_config.enabled:
        print("Error: modo live/paper no habilitado en la configuración.")
        return

    print(f"Venue: {live_config.venue} ({live_config.venue_type})")
    print(f"Capital inicial: {live_config.initial_capital:.2f} {live_config.base_currency}")
    print(f"Posiciones máximas: {live_config.max_positions}")
    print(f"Apalancamiento bruto máximo: {live_config.max_gross_leverage}x")

    # Instanciar la estrategia del laboratorio
    strategy_name = args.strategy.lower()
    strategy_map = {
        "cruce_medias": "laboratorio.estrategias.cruce_medias:CruceMediasStrategy",
        "donchian_breakout": "laboratorio.estrategias.donchian_breakout:DonchianBreakoutStrategy",
        "reversion_rsi": "laboratorio.estrategias.reversion_rsi:ReversionRSIStrategy",
    }

    if strategy_name not in strategy_map:
        print(f"Estrategia no reconocida: {args.strategy}")
        print(f"Opciones disponibles: {', '.join(strategy_map.keys())}")
        return

    module_path, class_name = strategy_map[strategy_name].split(":")
    mod = __import__(module_path, fromlist=[class_name])
    strategy_cls = getattr(mod, class_name)
    lab_strategy = strategy_cls(params={}, allow_short=True)

    symbols = [s.strip().upper() for s in args.symbols.split(",")]

    print(f"Estrategia: {strategy_name}")
    print(f"Símbolos: {symbols}")
    print(f"Conectando a {venue}...")

    try:
        run_live_strategy(live_config, lab_strategy, symbols)
    except KeyboardInterrupt:
        print("\nDetenido por el usuario.")
    except Exception as exc:
        print(f"\nError ejecutando estrategia: {exc}")
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Laboratorio local de backtesting")
    parser.add_argument("--demo", action="store_true", help="Ejecuta demo sintetica multi-activo")
    parser.add_argument("--config", type=str, help="Ruta a YAML de experimento con datos reales")
    parser.add_argument(
        "--preset",
        type=str,
        default=None,
        help="Preset sintetico (random_walk, regime, trend, mean_reversion, "
        "vol_clustering, crisis) para --demo o fallback de --config",
    )
    parser.add_argument(
        "--bars",
        type=int,
        default=None,
        help="Numero de barras sinteticas para --demo/fallback (por defecto 900)",
    )
    parser.add_argument(
        "--holdout",
        action="store_true",
        help="Evalua el Holdout Vault (solo una vez por experimento)",
    )
    parser.add_argument("--ingest", type=str, help="Ruta a archivo crudo (CSV, XLSX o Parquet)")
    parser.add_argument("--symbol", type=str, help="Simbolo destino al usar --ingest")
    parser.add_argument(
        "--market",
        type=str,
        default="cripto",
        help="Perfil de mercado para --ingest (acciones, cripto, forex o ruta YAML)",
    )
    parser.add_argument(
        "--tz",
        type=str,
        default="UTC",
        help="Zona horaria origen al usar --ingest (por defecto UTC)",
    )
    parser.add_argument(
        "--list-runs",
        action="store_true",
        help="Muestra el historial de corridas registradas en registry.sqlite",
    )
    parser.add_argument(
        "--paper",
        action="store_true",
        help="Ejecuta en modo paper trading (sin riesgo real)",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Ejecuta en modo live trading (con capital real)",
    )
    parser.add_argument(
        "--venue",
        type=str,
        default="SANDBOX",
        help="Venue de ejecución (SANDBOX, IBKR)",
    )
    parser.add_argument(
        "--live-strategy",
        action="store_true",
        help="Ejecuta una estrategia del laboratorio en modo live/paper",
    )
    parser.add_argument(
        "--symbols",
        type=str,
        default="AAPL,MSFT",
        help="Símbolos para modo live/paper (separados por coma, ej. AAPL,MSFT,BTCUSD)",
    )
    parser.add_argument(
        "--strategy",
        type=str,
        default="cruce_medias",
        help="Estrategia del laboratorio para --live-strategy "
        "(cruce_medias, donchian_breakout, reversion_rsi)",
    )
    args = parser.parse_args()

    root = find_project_root()

    if args.list_runs:
        reg = ExperimentRegistry(root / "resultados" / "registry.sqlite")
        runs = reg.list_runs()
        if not runs:
            print("Aun no hay corridas registradas en resultados/registry.sqlite.")
            return
        print(f"{'ID':<4} {'Fase':<8} {'Vered.':<6} {'Sharpe':<8} {'Ret%':<8} {'MDD%':<8} Exp")
        for r in runs:
            sr = f"{r['sharpe']:.2f}" if r["sharpe"] is not None else "-"
            ret = f"{r['total_return'] * 100:.1f}" if r["total_return"] is not None else "-"
            mdd = f"{r['max_drawdown'] * 100:.1f}" if r["max_drawdown"] is not None else "-"
            print(
                f"{r['trial_id']:<4} {r['phase']:<8} {r['verdict']:<6} "
                f"{sr:<8} {ret:<8} {mdd:<8} {r['exp_id']}"
            )
    elif args.ingest:
        if not args.symbol:
            raise SystemExit("Debes indicar --symbol cuando usas --ingest.")
        profile = load_market_profile(args.market, root=root)
        clean, meta = ingest_file(
            args.ingest,
            symbol=args.symbol,
            profile=profile,
            output_dir=root / "datos" / "procesado",
            metadata_dir=root / "datos" / "metadata",
            source_timezone=args.tz,
        )
        print(
            f"Ingestado {meta.symbol}: {len(clean)} barras "
            f"({meta.start_utc} -> {meta.end_utc})"
        )
        print(
            f"Duplicados quitados: {meta.duplicates_removed} | Gaps: {meta.missing_gaps_detected}"
        )
        print(f"SHA-256: {meta.sha256}")
    elif args.demo:
        cfg_path = root / "configuracion" / "experimentos" / "demo_cruce_medias.yaml"
        cfg = load_experiment_config(cfg_path)
        profile = load_market_profile(cfg.market_profile, root=root)
        n_bars = args.bars if args.bars is not None else 900
        bars = generate_multi_asset_dataset(
            cfg.symbols,
            n_bars=n_bars,
            periods_per_year=profile.periods_per_year,
            seed=cfg.random_seed,
            preset=args.preset or "regime",
            profile=profile,
        )
        out = run_experiment(cfg, bars, profile=profile, root_dir=root, data_source="synthetic")
        _print_summary(out)
    elif args.config:
        cfg = load_experiment_config(args.config)
        profile = load_market_profile(cfg.market_profile, root=root)
        bars, source = _load_real_bars(
            cfg.symbols,
            cfg.benchmark_symbol,
            root,
            profile=profile,
            seed=cfg.random_seed,
            n_bars=args.bars,
            preset=args.preset,
        )
        if source != "local":
            print(
                "Aviso: faltan datos locales procesados; usando dataset sintetico "
                f"(preset={args.preset or 'regime'}, barras={args.bars or 900})."
            )
        out = run_experiment(
            cfg,
            bars,
            profile=profile,
            root_dir=root,
            evaluate_holdout=args.holdout,
            data_source=source,
        )
        _print_summary(out)
    elif args.paper or args.live:
        _run_live_paper(args, root)
    elif args.live_strategy:
        _run_live_strategy(args, root)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
