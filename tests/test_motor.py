"""Tests criticos de Capa 2: causalidad, contabilidad, SL/TP pesimista, gaps y prioridad."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from laboratorio.estrategias.base import Strategy
from laboratorio.estrategias.cruce_medias import CruceMediasStrategy
from laboratorio.ingesta.sintetica import generate_multi_asset_dataset, generate_synthetic_ohlcv
from laboratorio.motor import NautilusBacktestEngine as BacktestEngine
from laboratorio.schemas import MarketProfile, Signal


class _AlwaysLongStrategy(Strategy):
    def generate_signals(self, bars_by_symbol: dict[str, pd.DataFrame]) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, df in bars_by_symbol.items():
            sigs.append(
                Signal(
                    timestamp=df.index[0].to_pydatetime(),
                    symbol=sym,
                    target_direction=1,
                    weight=1.0,
                    tag="always_long",
                )
            )
        return sigs


def _zero_cost_profile(periods_per_year: int = 365) -> MarketProfile:
    return MarketProfile(
        name="zero",
        periods_per_year=periods_per_year,
        tick_size=1e-6,
        step_size=1e-8,
        commission_pct=0.0,
        min_commission=0.0,
        slippage_bps=0.0,
        spread_bps=0.0,
        short_borrow_fee_annual=0.0,
        funding_rate_per_period=0.0,
        max_volume_participation=0.0,
        risk_free_rate_annual=0.0,
    )


def _costly_profile() -> MarketProfile:
    return MarketProfile(
        name="costly",
        periods_per_year=365,
        tick_size=0.01,
        step_size=0.0001,
        commission_pct=0.001,
        min_commission=1.0,
        slippage_bps=5.0,
        spread_bps=4.0,
        short_borrow_fee_annual=0.02,
        funding_rate_per_period=0.0001,
        max_volume_participation=0.10,
        risk_free_rate_annual=0.04,
    )


def test_truncation_causal_invariance() -> None:
    """Ejecutar hasta t vs T>t debe dar resultados identicos bit a bit hasta t."""
    bars = generate_multi_asset_dataset(["A", "B"], n_bars=260, seed=11)
    cut_ts = bars["A"].index[180]
    trunc_bars = {sym: df.loc[df.index <= cut_ts] for sym, df in bars.items()}

    eng = BacktestEngine(_costly_profile(), initial_capital=50_000.0, max_positions=2)
    strat = CruceMediasStrategy(
        params={"fast_window": 10, "slow_window": 30, "stop_loss_atr": 2.0, "take_profit_atr": 4.0}
    )

    res_full = eng.run(bars, strategy=strat)
    res_trunc = eng.run(trunc_bars, strategy=strat)

    eq_full_slice = res_full.equity_curve.loc[res_full.equity_curve.index <= cut_ts]
    pd.testing.assert_frame_equal(eq_full_slice, res_trunc.equity_curve, check_freq=False)


def test_accounting_conservation_exact() -> None:
    """Conservacion contable exacta incluyendo comisiones, slippage, spread y carry."""
    bars = generate_multi_asset_dataset(["X", "Y", "Z"], n_bars=250, seed=23)
    eng = BacktestEngine(_costly_profile(), initial_capital=100_000.0, max_positions=3)
    strat = CruceMediasStrategy(
        params={"fast_window": 10, "slow_window": 25, "stop_loss_atr": 2.0, "take_profit_atr": 3.5}
    )
    res = eng.run(bars, strategy=strat)

    expected_equity = (
        res.initial_capital
        + res.closed_gross_pnl
        + res.unrealized_pnl_ref
        - res.total_commission
        - res.total_slippage
        - res.total_spread
        - res.total_financing
    )
    assert res.final_equity == pytest.approx(expected_equity, abs=1e-5)


def test_always_long_matches_buy_and_hold() -> None:
    """Sin friccion, always-long ejecutado en open[1] debe igualar Buy & Hold desde open[1]."""
    df = generate_synthetic_ohlcv(n_bars=120, drift_annual=0.15, vol_annual=0.2, seed=5)
    eng = BacktestEngine(
        _zero_cost_profile(),
        initial_capital=10_000.0,
        sizing_mode="full_equity",
        risk_fraction_per_trade=1.0,
        max_positions=1,
    )
    res = eng.run({"SOLO": df}, strategy=_AlwaysLongStrategy())
    bh_final = 10_000.0 * (float(df["close"].iloc[-1]) / float(df["open"].iloc[1]))
    assert res.final_equity == pytest.approx(bh_final, rel=1e-5)


def test_pessimistic_sl_tp_collision_and_gap() -> None:
    """Colision intra-barra ejecuta SL primero; gap bajo SL ejecuta al open."""
    idx = pd.date_range("2025-01-01", periods=5, freq="1D", tz="UTC")
    # Barra 1: abre 100, toca SL=95 (low=90) y TP=105 (high=110) en la misma vela -> SL primero!
    df_collision = pd.DataFrame(
        {
            "open": [100.0, 100.0, 100.0, 100.0, 100.0],
            "high": [101.0, 110.0, 101.0, 101.0, 101.0],
            "low": [99.0, 90.0, 99.0, 99.0, 99.0],
            "close": [100.0, 100.0, 100.0, 100.0, 100.0],
            "volume": [1000.0] * 5,
        },
        index=idx,
    )
    eng = BacktestEngine(
        _zero_cost_profile(),
        initial_capital=10_000.0,
        sizing_mode="fixed_notional",
        risk_fraction_per_trade=1.0,
    )
    sig = Signal(
        timestamp=idx[0].to_pydatetime(),
        symbol="COL",
        target_direction=1,
        stop_loss=95.0,
        take_profit=105.0,
    )
    res = eng.run({"COL": df_collision}, signals=[sig])
    assert len(res.trades) == 1
    assert res.trades.iloc[0]["exit_reason"] == "stop_loss"
    assert res.trades.iloc[0]["exit_ref_price"] == pytest.approx(95.0)

    # Gap de apertura: entra en barra 1 (open=100), en barra 2 abre en 85 (< SL=95) -> fill en 85!
    df_gap = pd.DataFrame(
        {
            "open": [100.0, 100.0, 85.0, 90.0, 92.0],
            "high": [101.0, 101.0, 88.0, 92.0, 94.0],
            "low": [99.0, 99.0, 84.0, 89.0, 91.0],
            "close": [100.0, 100.0, 86.0, 91.0, 93.0],
            "volume": [1000.0] * 5,
        },
        index=idx,
    )
    res_gap = eng.run({"COL": df_gap}, signals=[sig])
    assert len(res_gap.trades) == 1
    assert res_gap.trades.iloc[0]["exit_reason"] == "stop_loss_gap"
    assert res_gap.trades.iloc[0]["exit_ref_price"] == pytest.approx(85.0)


def test_random_walk_zero_edge_loses_costs() -> None:
    """En promedio sobre caminatas aleatorias sin drift, una estrategia con costes pierde dinero."""
    eng = BacktestEngine(_costly_profile(), initial_capital=50_000.0, max_positions=1)
    strat = CruceMediasStrategy(params={"fast_window": 5, "slow_window": 15})
    returns = []
    for seed in range(100, 115):
        df = generate_synthetic_ohlcv(n_bars=250, drift_annual=0.0, vol_annual=0.2, seed=seed)
        res = eng.run({"RW": df}, strategy=strat)
        returns.append(res.final_equity / res.initial_capital - 1.0)
    assert float(np.mean(returns)) <= 0.01


def test_multi_asset_priority_deterministic() -> None:
    """Con max_positions=1 y dos senales simultaneas, gana siempre mayor priority_score."""
    idx = pd.date_range("2025-01-01", periods=5, freq="1D", tz="UTC")
    bar = pd.DataFrame(
        {
            "open": [100.0] * 5,
            "high": [101.0] * 5,
            "low": [99.0] * 5,
            "close": [100.0] * 5,
            "volume": [1e5] * 5,
        },
        index=idx,
    )
    sigs = [
        Signal(
            timestamp=idx[0].to_pydatetime(),
            symbol="AAA",
            target_direction=1,
            priority_score=0.1,
        ),
        Signal(
            timestamp=idx[0].to_pydatetime(),
            symbol="ZZZ",
            target_direction=1,
            priority_score=0.9,
        ),
    ]
    eng = BacktestEngine(_zero_cost_profile(), initial_capital=10_000.0, max_positions=1)
    res = eng.run({"AAA": bar, "ZZZ": bar}, signals=sigs)
    assert len(res.positions_snapshot) == 1
    assert res.positions_snapshot[0]["symbol"] == "ZZZ"


def test_lookahead_lag_guard() -> None:
    with pytest.raises(ValueError):
        BacktestEngine(_zero_cost_profile(), signal_lag_bars=-1, allow_lookahead_cheat=False)
