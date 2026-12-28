"""Tests de Capa 1: ingesta, integridad OHLCV, UTC, SHA-256 y alineacion."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from laboratorio.config import load_market_profile
from laboratorio.ingesta import (
    SYNTHETIC_PRESETS,
    align_series_calendar,
    generate_multi_asset_dataset,
    generate_synthetic_ohlcv,
    ingest_file,
    load_processed_parquet,
)
from laboratorio.ingesta.loader import DataIntegrityError


def test_ingest_csv_and_metadata(tmp_path: Path) -> None:
    df = generate_synthetic_ohlcv(n_bars=60, seed=7)
    raw = tmp_path / "sample.csv"
    df.reset_index().to_csv(raw, index=False)

    profile = load_market_profile("cripto")
    clean, meta = ingest_file(
        raw,
        symbol="TEST_COIN",
        profile=profile,
        output_dir=tmp_path / "proc",
        metadata_dir=tmp_path / "meta",
    )

    assert len(clean) == 60
    assert clean.index.tz is not None
    assert meta.sha256 and len(meta.sha256) == 64
    assert (tmp_path / "proc" / "TEST_COIN.parquet").exists()
    reloaded = load_processed_parquet(tmp_path / "proc" / "TEST_COIN.parquet")
    pd.testing.assert_frame_equal(clean, reloaded, check_freq=False)


def test_ingest_rejects_impossible_ohlc(tmp_path: Path) -> None:
    df = generate_synthetic_ohlcv(n_bars=20, seed=1)
    df.iloc[5, df.columns.get_loc("high")] = df.iloc[5]["low"] - 1.0
    raw = tmp_path / "bad.csv"
    df.reset_index().to_csv(raw, index=False)

    profile = load_market_profile("acciones")
    with pytest.raises(DataIntegrityError):
        ingest_file(
            raw,
            symbol="BAD",
            profile=profile,
            output_dir=tmp_path / "proc",
            metadata_dir=tmp_path / "meta",
        )


def test_calendar_alignment_inner() -> None:
    idx_crypto = pd.date_range("2024-01-01", periods=10, freq="1D", tz="UTC")
    idx_eq = pd.date_range("2024-01-01", periods=10, freq="B", tz="UTC")
    s1 = pd.Series(0.01, index=idx_crypto)
    s2 = pd.Series(0.02, index=idx_eq)
    a1, a2 = align_series_calendar(s1, s2)
    assert len(a1) == len(a2)
    assert a1.index.equals(a2.index)
    assert len(a1) < len(idx_crypto)


def test_synthetic_presets_reproducible_and_ohlc_consistent() -> None:
    for name in SYNTHETIC_PRESETS:
        df = generate_synthetic_ohlcv(n_bars=220, preset=name, seed=11)
        assert list(df.columns) == ["open", "high", "low", "close", "volume"]
        assert np.isfinite(df.to_numpy(dtype=float)).all()
        assert (df["high"] >= df[["open", "close"]].max(axis=1)).all()
        assert (df["low"] <= df[["open", "close"]].min(axis=1)).all()
        assert (df[["open", "high", "low", "close"]] > 0).all().all()
        assert (df["volume"] > 0).all()
    a = generate_synthetic_ohlcv(n_bars=150, preset="crisis", seed=5)
    b = generate_synthetic_ohlcv(n_bars=150, preset="crisis", seed=5)
    c = generate_synthetic_ohlcv(n_bars=150, preset="crisis", seed=6)
    pd.testing.assert_frame_equal(a, b)
    assert not a["close"].equals(c["close"])


def test_synthetic_presets_modify_distribution_shape() -> None:
    rw = generate_synthetic_ohlcv(n_bars=1200, preset="random_walk", seed=3)
    trend = generate_synthetic_ohlcv(n_bars=1200, preset="trend", seed=3)
    rw_r = np.log(rw["close"]).diff().dropna()
    tr_r = np.log(trend["close"]).diff().dropna()
    ac_rw = float(np.corrcoef(rw_r[:-1], rw_r[1:])[0, 1])
    ac_tr = float(np.corrcoef(tr_r[:-1], tr_r[1:])[0, 1])
    assert ac_tr > ac_rw + 0.05
    # Colas gruesas del preset con crisis frente al paseo aleatorio normal
    kurt_rw = float(rw_r.kurtosis())
    kurt_crisis = float(
        np.log(generate_synthetic_ohlcv(n_bars=1200, preset="crisis", seed=3)["close"])
        .diff()
        .dropna()
        .kurtosis()
    )
    assert kurt_crisis > kurt_rw


def test_synthetic_multi_asset_calendar_and_correlation() -> None:
    crypto_prof = load_market_profile("cripto")
    eq_prof = load_market_profile("acciones")
    bars_crypto = generate_multi_asset_dataset(
        ["A", "B"], n_bars=120, seed=7, preset="regime", profile=crypto_prof
    )
    bars_eq = generate_multi_asset_dataset(
        ["A", "B"], n_bars=120, seed=7, preset="regime", profile=eq_prof
    )
    # Cripto cotiza fines de semana; acciones solo dias habiles (freq='B')
    assert (bars_crypto["A"].index.dayofweek >= 5).any()
    assert (bars_eq["A"].index.dayofweek < 5).all()
    assert len(bars_eq["A"]) == 120

    data = generate_multi_asset_dataset(
        ["X", "Y"], n_bars=1500, seed=3, preset="random_walk", correlation=0.8
    )
    r0 = np.log(data["X"]["close"]).diff().dropna()
    r1 = np.log(data["Y"]["close"]).diff().dropna()
    assert float(np.corrcoef(r0, r1)[0, 1]) > 0.6

    with pytest.raises(ValueError):
        generate_synthetic_ohlcv(n_bars=50, preset="no_existe")
