"""Generador determinista de datos OHLCV sinteticos de alta fidelidad.

Incluye presets de regimenes (Markov), agrupamiento de volatilidad (GARCH-like),
colas gruesas (Student-t), saltos, autocorrelacion, correlacion multi-activo y
calendario segun el perfil de mercado (acciones/forex en dias habiles, cripto 24/7).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from laboratorio.schemas import MarketProfile

# Configuracion publica de presets (se expone en /api/overview para la UI)
SYNTHETIC_PRESETS: dict[str, dict[str, Any]] = {
    "random_walk": {
        "label": "Paseo aleatorio (GBM)",
        "description": (
            "Movimiento browniano geometrico sin autocorrelacion, "
            "sin regimenes y con colas normales."
        ),
        "drift_annual": 0.05,
        "vol_annual": 0.25,
        "autocorr": 0.0,
        "vol_clustering": 0.0,
        "tail_df": None,
        "jump_intensity": 0.0,
        "jump_mean": -0.03,
        "jump_std": 0.02,
        "regimes": None,
        "regime_duration_bars": 60.0,
    },
    "regime": {
        "label": "Regimenes (Markov)",
        "description": (
            "Estados persistentes alcista/lateral/bajista con cambio de volatilidad "
            "y saltos ocasionales."
        ),
        "drift_annual": 0.0,
        "vol_annual": 0.25,
        "autocorr": 0.0,
        "vol_clustering": 0.35,
        "tail_df": 5.0,
        "jump_intensity": 0.003,
        "jump_mean": -0.03,
        "jump_std": 0.02,
        "regimes": [
            {"name": "alcista", "drift": 0.45, "vol_mult": 1.0, "prob": 0.38},
            {"name": "lateral", "drift": 0.0, "vol_mult": 0.8, "prob": 0.32},
            {"name": "bajista", "drift": -0.40, "vol_mult": 1.45, "prob": 0.30},
        ],
        "regime_duration_bars": 55.0,
    },
    "trend": {
        "label": "Tendencia persistente",
        "description": (
            "Autocorrelacion positiva (momentum) con volatilidad agrupada y colas gruesas."
        ),
        "drift_annual": 0.12,
        "vol_annual": 0.22,
        "autocorr": 0.10,
        "vol_clustering": 0.45,
        "tail_df": 5.0,
        "jump_intensity": 0.002,
        "jump_mean": -0.025,
        "jump_std": 0.02,
        "regimes": None,
        "regime_duration_bars": 60.0,
    },
    "mean_reversion": {
        "label": "Reversion a la media",
        "description": "Autocorrelacion negativa de retornos (rebotes) con volatilidad moderada.",
        "drift_annual": 0.03,
        "vol_annual": 0.20,
        "autocorr": -0.14,
        "vol_clustering": 0.35,
        "tail_df": 6.0,
        "jump_intensity": 0.001,
        "jump_mean": -0.02,
        "jump_std": 0.015,
        "regimes": None,
        "regime_duration_bars": 60.0,
    },
    "vol_clustering": {
        "label": "Agrupamiento de volatilidad",
        "description": "GARCH(1,1)-like con rachas de alta y baja volatilidad y colas muy gruesas.",
        "drift_annual": 0.05,
        "vol_annual": 0.28,
        "autocorr": 0.0,
        "vol_clustering": 0.85,
        "tail_df": 4.0,
        "jump_intensity": 0.003,
        "jump_mean": -0.03,
        "jump_std": 0.025,
        "regimes": None,
        "regime_duration_bars": 60.0,
    },
    "crisis": {
        "label": "Crisis y crash",
        "description": (
            "Mezcla de calma, tension, crisis con alta volatilidad y recuperacion; "
            "saltos bajistas frecuentes."
        ),
        "drift_annual": 0.04,
        "vol_annual": 0.24,
        "autocorr": 0.0,
        "vol_clustering": 0.6,
        "tail_df": 4.0,
        "jump_intensity": 0.010,
        "jump_mean": -0.045,
        "jump_std": 0.03,
        "regimes": [
            {"name": "calma", "drift": 0.08, "vol_mult": 0.8, "prob": 0.45},
            {"name": "tension", "drift": -0.05, "vol_mult": 1.3, "prob": 0.32},
            {"name": "crisis", "drift": -0.55, "vol_mult": 2.2, "prob": 0.18},
            {"name": "recuperacion", "drift": 0.35, "vol_mult": 1.1, "prob": 0.05},
        ],
        "regime_duration_bars": 40.0,
    },
}

# Transiciones del regimen Markov: alta persistencia (duracion media en barras)
_REGIME_STAY_BARS = 55.0


def synthetic_freq_for_profile(profile: MarketProfile) -> str:
    """Devuelve la frecuencia pandas coherente con el calendario del perfil de mercado."""
    calendar = (profile.calendar or "").lower()
    asset_class = (profile.asset_class or "").lower()
    if calendar.startswith(("weekdays", "exchange", "fx")) or asset_class in {
        "equities",
        "etf",
        "forex",
        "futures",
    }:
        # date_range con freq='B' salta fines de semana (aprox. 252-260 sesiones/ano)
        return "B"
    return "1D"


def _resolve_preset(preset: str | None, regime_switch: bool) -> str:
    if preset is None:
        return "regime" if regime_switch else "random_walk"
    if preset not in SYNTHETIC_PRESETS:
        valid = ", ".join(sorted(SYNTHETIC_PRESETS))
        raise ValueError(f"Preset sintetico desconocido: {preset!r}. Usa uno de: {valid}.")
    return preset


def _markov_regime_path(
    rng: np.random.Generator, n_bars: int, cfg: dict[str, Any]
) -> tuple[np.ndarray, np.ndarray]:
    """Simula una cadena de Markov de regimenes y devuelve (drift_por_barra, vol_mult_por_barra)."""
    regimes = cfg.get("regimes")
    if not regimes:
        return np.zeros(n_bars, dtype=float), np.ones(n_bars, dtype=float)

    k = len(regimes)
    duration = max(5.0, float(cfg.get("regime_duration_bars", _REGIME_STAY_BARS)))
    stay = 1.0 - 1.0 / duration
    probs = np.array([float(r.get("prob", 1.0 / k)) for r in regimes], dtype=float)
    probs = np.clip(probs, 1e-9, None)
    probs = probs / probs.sum()

    # Matriz de transicion: P[i,i]=stay; el resto se reparte segun prob (normalizada sin i)
    trans = np.zeros((k, k), dtype=float)
    for i in range(k):
        trans[i, i] = stay
        other = probs.copy()
        other[i] = 0.0
        other_sum = float(other.sum())
        if other_sum > 0:
            trans[i] += (1.0 - stay) * other / other_sum

    states = np.empty(n_bars, dtype=np.int8)
    state = int(rng.choice(k, p=probs))
    states[0] = state
    for t in range(1, n_bars):
        state = int(rng.choice(k, p=trans[state]))
        states[t] = state

    drift_by_state = np.array([float(r["drift"]) for r in regimes], dtype=float)
    vol_by_state = np.array([float(r["vol_mult"]) for r in regimes], dtype=float)
    return drift_by_state[states], vol_by_state[states]


def _simulate_log_returns(
    rng: np.random.Generator,
    n_bars: int,
    *,
    drift_annual: float,
    vol_annual: np.ndarray,
    periods_per_year: int,
    cfg: dict[str, Any],
    correlation: float,
) -> np.ndarray:
    """Simula matriz (T, N) de log-retornos correlacionados con regimenes/GARCH/colas/saltos."""
    n_assets = len(vol_annual)
    dt = 1.0 / float(periods_per_year)
    sigma_bar = np.asarray(vol_annual, dtype=float) * np.sqrt(dt)

    # 1) Regimenes comunes (Markov) con multiplicador de volatilidad
    regime_drift, regime_vol = _markov_regime_path(rng, n_bars, cfg)

    # 2) Innovaciones correlacionadas (factor comun + idiosincrasico)
    rho = float(np.clip(correlation, 0.0, 0.95)) if n_assets > 1 else 0.0
    common = rng.standard_normal(n_bars)
    idio = rng.standard_normal((n_bars, n_assets))
    innovations = np.sqrt(rho) * common[:, None] + np.sqrt(1.0 - rho) * idio

    # 3) Colas gruesas: mezcla multivariate-t por barra (conserva correlacion)
    tail_df = cfg.get("tail_df")
    if tail_df is not None and float(tail_df) > 2.0:
        df_t = float(tail_df)
        scale = rng.chisquare(df_t, size=n_bars)
        mix = np.sqrt((df_t - 2.0) / np.maximum(scale, 1e-6))
        innovations *= np.minimum(mix, 6.0)[:, None]

    # 4) GARCH(1,1)-like por activo: h_t = base + alpha*e_{t-1}^2 + beta*h_{t-1}
    clustering = float(np.clip(cfg.get("vol_clustering", 0.0), 0.0, 0.98))
    garch_scale = np.ones_like(innovations)
    if clustering > 1e-6 and n_bars > 1:
        alpha = 0.12 * clustering
        beta = 0.83 * clustering
        base = 1.0 - alpha - beta
        h = np.ones((n_bars, n_assets), dtype=float)
        for t in range(1, n_bars):
            h[t] = base + alpha * (innovations[t - 1] ** 2) + beta * h[t - 1]
        garch_scale = np.sqrt(h)

    # 5) Autocorrelacion AR(1) de retornos estandarizados (conserva varianza unitaria)
    phi = float(np.clip(cfg.get("autocorr", 0.0), -0.5, 0.5))
    eps = innovations * garch_scale
    if abs(phi) > 1e-9 and n_bars > 1:
        ar = np.empty_like(eps)
        ar[0] = eps[0]
        for t in range(1, n_bars):
            ar[t] = phi * ar[t - 1] + eps[t]
        std_bars = ar * np.sqrt(1.0 - phi**2)
    else:
        std_bars = eps

    # 6) Saltos: intensidad por barra, tamano normal sesgado a la baja
    jump_intensity = float(np.clip(cfg.get("jump_intensity", 0.0), 0.0, 0.25))
    jump_mean = float(cfg.get("jump_mean", -0.03))
    jump_std = float(cfg.get("jump_std", 0.02))
    jumps = np.zeros((n_bars, n_assets), dtype=float)
    if jump_intensity > 0:
        mask = rng.random((n_bars, n_assets)) < jump_intensity
        jumps = np.where(mask, rng.normal(jump_mean, jump_std, size=(n_bars, n_assets)), 0.0)

    # 7) Log-retornos: drift + regimen + volatilidad condicional + saltos
    drift_base = drift_annual * dt
    drift_path = drift_base + regime_drift[:, None] * dt
    # Correccion de Ito (-0.5*sigma^2) usando la varianza condicional por barra
    vol_path = sigma_bar[None, :] * regime_vol[:, None] * garch_scale
    drift_path = drift_path - 0.5 * np.square(sigma_bar[None, :] * regime_vol[:, None])
    return drift_path + std_bars * vol_path + jumps


def _build_ohlcv_frame(
    log_rets: np.ndarray,
    *,
    start_price: float,
    rng: np.random.Generator,
    sigma_bar: float,
    index: pd.DatetimeIndex,
) -> pd.DataFrame:
    """Construye un DataFrame OHLCV valido (velas coherentes) a partir de log-retornos."""
    closes = start_price * np.exp(np.cumsum(log_rets))
    prev_closes = np.concatenate(([start_price], closes[:-1]))

    gap_noise = rng.normal(0.0, sigma_bar * 0.15, size=len(closes))
    opens = prev_closes * np.exp(gap_noise)

    body_high = np.maximum(opens, closes)
    body_low = np.minimum(opens, closes)
    wick_up = np.abs(rng.normal(0.0, sigma_bar * 0.45, size=len(closes)))
    wick_down = np.abs(rng.normal(0.0, sigma_bar * 0.45, size=len(closes)))
    highs = body_high * np.exp(wick_up)
    lows = body_low * np.exp(-wick_down)

    # Volumen correlacionado con la magnitud del retorno (estilo volumen-climax)
    sigma_safe = max(float(sigma_bar), 1e-9)
    abs_move = np.minimum(np.abs(log_rets) / sigma_safe, 5.0)
    volumes = rng.lognormal(mean=11.0, sigma=0.5, size=len(closes)) * (1.0 + 0.8 * abs_move)

    return pd.DataFrame(
        {
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        },
        index=index,
    )


def generate_synthetic_ohlcv(
    n_bars: int = 1000,
    *,
    start_price: float = 100.0,
    drift_annual: float | None = None,
    vol_annual: float | None = None,
    periods_per_year: int = 365,
    freq: str = "1D",
    start_date: str = "2021-01-01",
    seed: int = 42,
    regime_switch: bool = False,
    preset: str | None = None,
    autocorr: float | None = None,
    vol_clustering: float | None = None,
    tail_df: float | None = None,
    jump_intensity: float | None = None,
) -> pd.DataFrame:
    """Genera una serie OHLCV sintetica valida y reproducible.

    Compatibilidad: sin `preset` ni `regime_switch`, es un GBM clasico con
    `drift_annual` (por defecto 0.0) y `vol_annual` (por defecto 0.25).
    Con `preset` (ver SYNTHETIC_PRESETS) usa el modelo avanzado correspondiente.
    """
    if n_bars < 1:
        raise ValueError("n_bars debe ser >= 1.")
    if periods_per_year <= 0:
        raise ValueError("periods_per_year debe ser > 0.")

    rng = np.random.default_rng(seed)
    preset_requested = preset is not None
    name = _resolve_preset(preset, regime_switch)
    cfg = dict(SYNTHETIC_PRESETS[name])

    if not preset_requested and not regime_switch:
        # Modo GBM clasico (compatibilidad hacia atras exacta en semantica)
        eff_drift = 0.0 if drift_annual is None else float(drift_annual)
        eff_vol = 0.25 if vol_annual is None else float(vol_annual)
        cfg.update(
            {
                "drift_annual": eff_drift,
                "vol_annual": eff_vol,
                "regimes": None,
                "autocorr": 0.0,
                "vol_clustering": 0.0,
                "tail_df": None,
                "jump_intensity": 0.0,
            }
        )
    else:
        eff_drift = float(cfg["drift_annual"] if drift_annual is None else drift_annual)
        eff_vol = float(cfg["vol_annual"] if vol_annual is None else vol_annual)
        cfg["drift_annual"] = eff_drift
        cfg["vol_annual"] = eff_vol
        if autocorr is not None:
            cfg["autocorr"] = autocorr
        if vol_clustering is not None:
            cfg["vol_clustering"] = vol_clustering
        if tail_df is not None:
            cfg["tail_df"] = tail_df
        if jump_intensity is not None:
            cfg["jump_intensity"] = jump_intensity

    log_returns = _simulate_log_returns(
        rng,
        n_bars,
        drift_annual=eff_drift,
        vol_annual=np.array([eff_vol], dtype=float),
        periods_per_year=periods_per_year,
        cfg=cfg,
        correlation=0.0,
    )[:, 0]

    sigma_bar = eff_vol * np.sqrt(1.0 / float(periods_per_year))
    index = pd.date_range(start=start_date, periods=n_bars, freq=freq, tz="UTC", name="timestamp")
    return _build_ohlcv_frame(
        log_returns,
        start_price=start_price,
        rng=rng,
        sigma_bar=sigma_bar,
        index=index,
    )


def generate_multi_asset_dataset(
    symbols: list[str],
    n_bars: int = 1000,
    *,
    periods_per_year: int | None = None,
    freq: str | None = None,
    start_date: str = "2021-01-01",
    seed: int = 42,
    regime_switch: bool = True,
    preset: str | None = None,
    correlation: float = 0.35,
    profile: MarketProfile | None = None,
) -> dict[str, pd.DataFrame]:
    """Genera un diccionario symbol -> DataFrame OHLCV multi-activo correlacionado.

    Si se pasa `profile`, usa su calendario (dias habiles para acciones/forex, 24/7
    para cripto) y su `periods_per_year`.
    """
    if not symbols:
        return {}
    if n_bars < 1:
        raise ValueError("n_bars debe ser >= 1.")
    if profile is not None:
        if periods_per_year is None:
            periods_per_year = profile.periods_per_year
        freq = synthetic_freq_for_profile(profile) if freq is None else freq
    if periods_per_year is None:
        periods_per_year = 365
    if freq is None:
        freq = "1D"

    name = _resolve_preset(preset, regime_switch)
    cfg = dict(SYNTHETIC_PRESETS[name])
    if preset is None and not regime_switch:
        # Compatibilidad con el multi-activo GBM historico (sin regimenes)
        cfg.update(
            {
                "regimes": None,
                "autocorr": 0.0,
                "vol_clustering": 0.0,
                "tail_df": None,
                "jump_intensity": 0.0,
            }
        )

    rng = np.random.default_rng(seed)
    n_assets = len(symbols)
    # Cada activo tiene algo mas de volatilidad que el anterior; drift base comun
    vol_annual = np.array([float(cfg["vol_annual"]) * (1.0 + 0.15 * i) for i in range(n_assets)])
    drift_annual = float(cfg["drift_annual"])

    log_returns = _simulate_log_returns(
        rng,
        n_bars,
        drift_annual=drift_annual,
        vol_annual=vol_annual,
        periods_per_year=periods_per_year,
        cfg=cfg,
        correlation=correlation,
    )

    index = pd.date_range(start=start_date, periods=n_bars, freq=freq, tz="UTC", name="timestamp")
    dataset: dict[str, pd.DataFrame] = {}
    for i, symbol in enumerate(symbols):
        sigma_bar = float(vol_annual[i]) * np.sqrt(1.0 / float(periods_per_year))
        dataset[symbol] = _build_ohlcv_frame(
            log_returns[:, i],
            start_price=100.0 * (1.0 + 0.5 * i),
            rng=rng,
            sigma_bar=sigma_bar,
            index=index,
        )
    return dataset
