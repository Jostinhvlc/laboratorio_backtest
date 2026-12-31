"""Servidor FastAPI local para subir datos, correr experimentos y explorar reportes."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Annotated, Any

import numpy as np
import pandas as pd
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from laboratorio.config import find_project_root, load_market_profile
from laboratorio.estrategias import STRATEGY_REGISTRY, STRATEGY_SCHEMAS
from laboratorio.ingesta.loader import (
    DataIntegrityError,
    ingest_file,
    inspect_file,
    load_processed_parquet,
    peek_raw_file,
    read_metadata,
    save_processed_dataset,
    suggest_column_map,
    summarize_quality,
)
from laboratorio.ingesta.sintetica import SYNTHETIC_PRESETS, generate_multi_asset_dataset
from laboratorio.pipeline import run_experiment
from laboratorio.registro.tracker import ExperimentRegistry, HoldoutAlreadyUsedError
from laboratorio.reportes.graficos import export_html_report
from laboratorio.schemas import ExperimentConfig, PassFailCriteria
from laboratorio.web.live_views import register_live_routes

STATIC_DIR = Path(__file__).parent / "static"
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
CHART_LABELS: dict[str, str] = {
    "01_equity_drawdown.png": "Equity & Drawdown",
    "02_retornos_vs_benchmark.png": "Retornos vs Benchmark",
    "03_histograma_retornos_var.png": "Histograma, VaR & CVaR",
    "04_scatter_beta.png": "Dispersión Alpha / Beta",
    "05_walk_forward_oos.png": "Purged Walk-Forward OOS",
    "06_sensibilidad_parametros.png": "Sensibilidad ±20%",
    "07_coin_toss_null_vs_real.png": "Coin Toss (Real vs Nulo)",
    "08_monte_carlo_mdd.png": "Monte Carlo MDD",
    "09_heatmap_sensibilidad.png": "Heatmap 2D de Sensibilidad",
    "10_regimenes_gmm.png": "Regimenes GMM (scikit-learn)",
    "11_diagnostico_datos.png": "Diagnostico de Datos",
    "12_perfil_metricas.png": "Perfil de Metricas",
}
CHART_CATEGORIES: dict[str, str] = {
    "01_equity_drawdown.png": "performance",
    "02_retornos_vs_benchmark.png": "performance",
    "03_histograma_retornos_var.png": "performance",
    "04_scatter_beta.png": "performance",
    "05_walk_forward_oos.png": "robustness",
    "06_sensibilidad_parametros.png": "robustness",
    "09_heatmap_sensibilidad.png": "robustness",
    "07_coin_toss_null_vs_real.png": "stress",
    "08_monte_carlo_mdd.png": "stress",
    "10_regimenes_gmm.png": "stress",
    "11_diagnostico_datos.png": "robustness",
    "12_perfil_metricas.png": "performance",
}


def _compute_monthly_returns(eq_df: pd.DataFrame) -> list[dict[str, Any]]:
    """Agrupa retornos por ano y mes (estilo QuantStats) incluyendo YTD."""
    if eq_df.empty or "returns" not in eq_df.columns:
        return []
    rets = eq_df["returns"].dropna().astype(float)
    if rets.empty:
        return []
    monthly = (1.0 + rets).groupby([rets.index.year, rets.index.month]).prod() - 1.0
    rows: list[dict[str, Any]] = []
    for year in sorted({int(idx[0]) for idx in monthly.index}):
        months: list[float | None] = []
        ytd_factor = 1.0
        has_any = False
        for m in range(1, 13):
            key = (year, m)
            if key in monthly.index:
                val = float(monthly.loc[key])
                months.append(round(val * 100.0, 2))
                ytd_factor *= 1.0 + val
                has_any = True
            else:
                months.append(None)
        if has_any:
            rows.append(
                {
                    "year": year,
                    "months": months,
                    "ytd": round((ytd_factor - 1.0) * 100.0, 2),
                }
            )
    return rows


def _compute_side_breakdown(tr_df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    """Desglose Total / Long / Short estilo TradingView Strategy Tester."""

    def _stats(sub: pd.DataFrame) -> dict[str, Any]:
        n = int(len(sub))
        if n == 0:
            return {
                "n_trades": 0,
                "win_rate": None,
                "net_pnl": 0.0,
                "gross_profit": 0.0,
                "gross_loss": 0.0,
                "profit_factor": None,
                "avg_trade": None,
                "avg_win": None,
                "avg_loss": None,
                "avg_bars": None,
                "total_costs": 0.0,
            }
        pnl = sub["net_pnl"].astype(float)
        wins = pnl[pnl > 0]
        losses = pnl[pnl <= 0]
        gp = float(wins.sum())
        gl = float(losses.sum())
        pf = round(gp / abs(gl), 2) if gl < -1e-12 else (None if gp <= 0 else 999.0)
        costs = 0.0
        for c in ("commission_cost", "slippage_cost", "spread_cost", "financing_cost"):
            if c in sub.columns:
                costs += float(sub[c].fillna(0.0).sum())
        return {
            "n_trades": n,
            "win_rate": round(float(len(wins) / n), 4),
            "net_pnl": round(float(pnl.sum()), 2),
            "gross_profit": round(gp, 2),
            "gross_loss": round(gl, 2),
            "profit_factor": pf,
            "avg_trade": round(float(pnl.mean()), 2),
            "avg_win": round(float(wins.mean()), 2) if len(wins) else None,
            "avg_loss": round(float(losses.mean()), 2) if len(losses) else None,
            "avg_bars": round(float(sub["bars_held"].astype(float).mean()), 1)
            if "bars_held" in sub.columns
            else None,
            "total_costs": round(costs, 2),
        }

    if tr_df.empty:
        empty = _stats(tr_df)
        return {"all": empty, "long": empty, "short": empty}
    return {
        "all": _stats(tr_df),
        "long": _stats(tr_df[tr_df["direction"] == "long"]),
        "short": _stats(tr_df[tr_df["direction"] == "short"]),
    }


class RunRequest(BaseModel):
    """Solicitud del dashboard para lanzar una corrida de validacion."""

    mode: str = Field(default="demo", pattern="^(demo|real)$")
    evaluate_holdout: bool = False
    experiment_name: str = "demo_cruce_medias"
    hypothesis: str = (
        "Captura de tendencia multi-activo mediante cruce de medias causales con gestion ATR."
    )
    strategy_name: str = "cruce_medias"
    market_profile: str = "cripto"
    symbols: list[str] = Field(default_factory=lambda: ["ACTIVO_A", "ACTIVO_B", "ACTIVO_C"])
    benchmark_symbol: str = "ACTIVO_A"
    initial_capital: float = Field(default=100_000.0, gt=0)
    sizing_mode: str = "compounding"
    risk_fraction_per_trade: float = Field(default=0.30, gt=0, le=5.0)
    max_positions: int = Field(default=3, ge=1)
    max_gross_leverage: float = Field(default=1.0, gt=0)
    allow_short: bool = True
    holdout_fraction: float = Field(default=0.25, gt=0, lt=0.6)
    random_seed: int = 42
    n_bars_demo: int = Field(default=900, ge=250, le=5000)
    synthetic_preset: str = Field(default="regime")
    synthetic_correlation: float = Field(default=0.35, ge=0.0, le=0.95)
    auto_fallback_synthetic: bool = True
    coin_toss_simulations: int = Field(default=1000, ge=100, le=5000)
    monte_carlo_simulations: int = Field(default=1000, ge=100, le=5000)
    walk_forward_splits: int = Field(default=5, ge=2, le=12)
    purge_bars: int = Field(default=5, ge=0, le=50)
    embargo_bars: int = Field(default=5, ge=0, le=50)
    strategy_params: dict[str, Any] = Field(
        default_factory=lambda: {
            "fast_window": 15,
            "slow_window": 45,
            "atr_window": 14,
            "stop_loss_atr": 2.5,
            "take_profit_atr": 4.5,
        }
    )
    pass_fail_criteria: PassFailCriteria = Field(default_factory=PassFailCriteria)


class SyntheticPreviewRequest(BaseModel):
    """Parametros para previsualizar un dataset sintetico sin persistirlo."""

    symbols: list[str] = Field(default_factory=lambda: ["ACTIVO_A", "ACTIVO_B", "ACTIVO_C"])
    market_profile: str = "cripto"
    preset: str = "regime"
    n_bars: int = Field(default=900, ge=250, le=5000)
    seed: int = 42
    correlation: float = Field(default=0.35, ge=0.0, le=0.95)


class SyntheticMaterializeRequest(SyntheticPreviewRequest):
    """Parametros para generar y guardar un dataset sintetico como Parquet + metadata."""

    overwrite: bool = True


def _synthetic_presets_payload() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for name, cfg in SYNTHETIC_PRESETS.items():
        items.append(
            {
                "name": name,
                "label": cfg.get("label", name),
                "description": cfg.get("description", ""),
                "drift_annual": cfg.get("drift_annual"),
                "vol_annual": cfg.get("vol_annual"),
                "autocorr": cfg.get("autocorr"),
                "vol_clustering": cfg.get("vol_clustering"),
                "tail_df": cfg.get("tail_df"),
                "jump_intensity": cfg.get("jump_intensity"),
                "has_regimes": bool(cfg.get("regimes")),
            }
        )
    return items


def _generate_synthetic(
    symbols: list[str],
    *,
    market_profile: str,
    preset: str,
    n_bars: int,
    seed: int,
    correlation: float,
    profile: Any = None,
) -> dict[str, pd.DataFrame]:
    prof = profile or load_market_profile(market_profile, root=_get_root())
    return generate_multi_asset_dataset(
        symbols,
        n_bars=n_bars,
        periods_per_year=prof.periods_per_year,
        seed=seed,
        preset=preset,
        correlation=correlation,
        profile=prof,
    )


def _get_root() -> Path:
    return find_project_root(Path(__file__).resolve())


def _safe_segment(value: str, label: str = "nombre") -> str:
    cleaned = value.strip()
    if not cleaned or not SAFE_NAME_RE.match(cleaned) or ".." in cleaned:
        raise HTTPException(status_code=400, detail=f"{label} invalido: {value}")
    return cleaned


def _list_markets(root: Path) -> list[dict[str, Any]]:
    markets_dir = root / "configuracion" / "mercados"
    out: list[dict[str, Any]] = []
    if not markets_dir.exists():
        return out
    for p in sorted(markets_dir.glob("*.yaml")):
        profile = load_market_profile(p, root=root)
        out.append(profile.model_dump())
    return out


_DATASET_VISUAL_CACHE: dict[str, tuple[int, int, str, dict[str, Any]]] = {}


def _sig_round(value: float, sig: int = 6) -> float:
    try:
        fv = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not np.isfinite(fv):
        return 0.0
    if fv == 0.0:
        return 0.0
    return float(f"{fv:.{sig}g}")


def _source_type(source_file: str) -> str:
    text = (source_file or "").lower()
    if "synthetic" in text or "sintet" in text:
        return "synthetic"
    if "yahoo" in text:
        return "yahoo"
    return "local"


def _sample_indices(n: int, max_points: int) -> list[int]:
    if n <= 0:
        return []
    if n <= max_points:
        return list(range(n))
    idx = np.linspace(0, n - 1, max_points).round().astype(int)
    return sorted(set(int(i) for i in idx))


def _sparkline(close: pd.Series, points: int = 84) -> list[float]:
    series = pd.Series(close, dtype=float).dropna()
    if series.empty:
        return []
    idx = _sample_indices(len(series), points)
    return [_sig_round(float(series.iloc[i]), 6) for i in idx]


def _coverage_strip(df: pd.DataFrame, coverage: dict[str, Any]) -> list[int]:
    n = len(df)
    if n == 0:
        return []
    buckets = int(min(72, max(12, n)))
    span = (df.index[-1] - df.index[0]).total_seconds()
    if span <= 0:
        return [2]
    pos = (df.index - df.index[0]).total_seconds().to_numpy(dtype=float)
    bins = np.clip(
        np.floor(pos / (span + 1e-9) * (buckets - 0.0001)).astype(int), 0, buckets - 1
    )
    counts = np.bincount(bins, minlength=buckets)
    expected_total = max(float(coverage.get("expected_bars", n) or n), 1.0)
    expected_per_bin = max(expected_total / buckets, 1e-9)
    strip: list[int] = []
    for count in counts:
        ratio = float(count) / expected_per_bin
        strip.append(2 if ratio >= 0.78 else 1 if ratio >= 0.22 else 0)
    return strip


def _gap_rows(df: pd.DataFrame, limit: int = 80) -> dict[str, Any]:
    n = len(df)
    if n < 3:
        return {"gaps": [], "total": 0}
    diffs = df.index.to_series().diff()
    median_step = diffs.dropna().median()
    if pd.isna(median_step) or median_step <= pd.Timedelta(0):
        return {"gaps": [], "total": 0}
    rows: list[dict[str, Any]] = []
    for i in range(1, n):
        delta = df.index[i] - df.index[i - 1]
        if delta <= median_step * 1.5:
            continue
        missing = max(1, int(round(float(delta / median_step))) - 1)
        kind = "hueco"
        if (
            pd.Timedelta(hours=20) <= median_step <= pd.Timedelta(hours=25)
            and delta <= pd.Timedelta(days=4)
        ):
            between = pd.bdate_range(
                (df.index[i - 1] + pd.Timedelta(days=1)).normalize(),
                (df.index[i] - pd.Timedelta(days=1)).normalize(),
            )
            if len(between) == 0:
                kind = "fin de semana"
                missing = 0
        rows.append(
            {
                "start": df.index[i - 1].strftime("%Y-%m-%d %H:%M"),
                "end": df.index[i].strftime("%Y-%m-%d %H:%M"),
                "missing_bars": int(missing),
                "kind": kind,
            }
        )
    return {"gaps": rows[:limit], "total": len(rows)}


def _schema_rows(df: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {
            "name": "timestamp",
            "dtype": "datetime64[ns, UTC]",
            "null_pct": 0.0,
            "min": df.index[0].strftime("%Y-%m-%d %H:%M") if len(df) else None,
            "max": df.index[-1].strftime("%Y-%m-%d %H:%M") if len(df) else None,
            "sample": df.index[0].strftime("%Y-%m-%d %H:%M") if len(df) else None,
        }
    ]
    sample_vals = df.iloc[0].to_dict() if len(df) else {}
    for col in df.columns:
        series = df[col]
        null_pct = round(float(series.isna().mean() * 100.0), 2) if len(series) else 0.0
        if pd.api.types.is_numeric_dtype(series):
            valid = series.dropna().astype(float)
            mn = _sig_round(float(valid.min()), 8) if len(valid) else None
            mx = _sig_round(float(valid.max()), 8) if len(valid) else None
        else:
            non_null = series.dropna().astype(str)
            mn = non_null.min() if len(non_null) else None
            mx = non_null.max() if len(non_null) else None
        raw_sample = sample_vals.get(col)
        try:
            if raw_sample is None or pd.isna(raw_sample):
                sample: Any = None
            elif hasattr(raw_sample, "item"):
                sample = _sig_round(float(raw_sample.item()), 8)
            else:
                sample = _sig_round(float(raw_sample), 8)
        except (TypeError, ValueError):
            sample = str(raw_sample)
        rows.append(
            {
                "name": str(col),
                "dtype": str(series.dtype),
                "null_pct": null_pct,
                "min": mn,
                "max": mx,
                "sample": sample,
            }
        )
    return rows


def _records(df_part: pd.DataFrame) -> list[dict[str, Any]]:
    part = df_part.copy()
    part.index = pd.DatetimeIndex(part.index).strftime("%Y-%m-%d %H:%M")
    part.index.name = "timestamp"
    return part.reset_index().to_dict(orient="records")


def _dataset_visuals(root: Path, meta: Any, pq: Path) -> dict[str, Any]:
    st = pq.stat()
    cached = _DATASET_VISUAL_CACHE.get(str(pq))
    if (
        cached
        and cached[0] == st.st_mtime_ns
        and cached[1] == st.st_size
        and cached[2] == meta.market
    ):
        return cached[3]
    df = load_processed_parquet(pq)
    try:
        profile = load_market_profile(meta.market, root=root)
    except Exception:
        profile = None
    stats = {
        "duplicates_removed": meta.duplicates_removed,
        "missing_gaps_detected": meta.missing_gaps_detected,
        "outliers_flagged": meta.outliers_flagged,
    }
    quality = summarize_quality(df, stats, profile)
    close = df["close"].astype(float)
    total_ret = (
        round((float(close.iloc[-1]) / float(close.iloc[0]) - 1.0) * 100.0, 2)
        if len(close) and float(close.iloc[0]) != 0
        else None
    )
    visuals: dict[str, Any] = {
        "source_type": _source_type(meta.source_file),
        "quality": quality,
        "sparkline": _sparkline(close, 84),
        "coverage_strip": _coverage_strip(df, quality),
        "total_return_pct": total_ret,
        "bars_per_year": getattr(profile, "periods_per_year", None),
    }
    _DATASET_VISUAL_CACHE[str(pq)] = (st.st_mtime_ns, st.st_size, meta.market, visuals)
    return visuals


def _list_datasets(root: Path) -> list[dict[str, Any]]:
    meta_dir = root / "datos" / "metadata"
    proc_dir = root / "datos" / "procesado"
    items: list[dict[str, Any]] = []
    if not meta_dir.exists():
        return items
    for mp in sorted(meta_dir.glob("*.json")):
        try:
            meta = read_metadata(mp)
            data = meta.model_dump()
            pq = proc_dir / f"{meta.symbol}.parquet"
            data["parquet_exists"] = pq.exists()
            data["size_kb"] = round(pq.stat().st_size / 1024, 1) if pq.exists() else 0.0
            if pq.exists():
                data.update(_dataset_visuals(root, meta, pq))
            else:
                data.update(
                    {
                        "source_type": _source_type(meta.source_file),
                        "quality": None,
                        "sparkline": [],
                        "coverage_strip": [],
                        "total_return_pct": None,
                    }
                )
            items.append(data)
        except Exception:
            continue
    return items


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


app = FastAPI(title="Laboratorio Local de Backtesting", version="0.1.0")
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

register_live_routes(app)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/holdout-status")
def holdout_status(experiment_name: str) -> dict[str, Any]:
    root = _get_root()
    reg = ExperimentRegistry(root / "resultados" / "registry.sqlite")
    name = experiment_name.strip()
    return {"experiment_name": name, "used": reg.has_holdout_run(name) if name else False}


@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    root = _get_root()
    reg = ExperimentRegistry(root / "resultados" / "registry.sqlite")
    runs = list(reversed(reg.list_runs()))
    pass_count = sum(1 for r in runs if r["verdict"] == "PASS")
    fail_count = sum(1 for r in runs if r["verdict"] == "FAIL")
    return {
        "project_root": str(root),
        "n_trials_total": len(runs),
        "pass_count": pass_count,
        "fail_count": fail_count,
        "strategies": sorted(STRATEGY_REGISTRY.keys()),
        "strategy_schemas": STRATEGY_SCHEMAS,
        "markets": _list_markets(root),
        "datasets": _list_datasets(root),
        "synthetic_presets": _synthetic_presets_payload(),
        "has_local_data": bool(list((root / "datos" / "procesado").glob("*.parquet")))
        if (root / "datos" / "procesado").exists()
        else False,
        "runs": runs,
    }


@app.post("/api/synthetic/preview")
def synthetic_preview(req: SyntheticPreviewRequest) -> dict[str, Any]:
    """Genera un dataset sintetico en memoria y devuelve estadisticas descriptivas."""
    if req.preset not in SYNTHETIC_PRESETS:
        raise HTTPException(status_code=400, detail=f"Preset sintetico desconocido: {req.preset}")
    symbols = [s.strip() for s in req.symbols if s.strip()]
    if not symbols:
        raise HTTPException(status_code=400, detail="Debes indicar al menos un simbolo.")
    try:
        profile = load_market_profile(req.market_profile, root=_get_root())
        bars = _generate_synthetic(
            symbols,
            market_profile=req.market_profile,
            preset=req.preset,
            n_bars=req.n_bars,
            seed=req.seed,
            correlation=req.correlation,
            profile=profile,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ppy = float(profile.periods_per_year)
    series_stats: list[dict[str, Any]] = []
    returns_cols: dict[str, pd.Series] = {}
    for sym, df in bars.items():
        close = df["close"].astype(float)
        rets = close.pct_change().dropna()
        returns_cols[sym] = rets
        peak = close.cummax()
        dd = float((close / peak - 1.0).min())
        sp_idx = _sample_indices(len(close), 64)
        sp_base = float(close.iloc[0]) if len(close) and float(close.iloc[0]) != 0 else 1.0
        sparkline = [round(float(close.iloc[i]) / sp_base * 100.0, 2) for i in sp_idx]
        series_stats.append(
            {
                "symbol": sym,
                "bars": int(len(df)),
                "start": df.index[0].strftime("%Y-%m-%d"),
                "end": df.index[-1].strftime("%Y-%m-%d"),
                "start_price": round(float(close.iloc[0]), 2),
                "end_price": round(float(close.iloc[-1]), 2),
                "total_return_pct": round(float(close.iloc[-1] / close.iloc[0] - 1.0) * 100.0, 2),
                "max_drawdown_pct": round(dd * 100.0, 2),
                "volatility_annual_pct": round(
                    float(rets.std(ddof=1)) * float(np.sqrt(ppy)) * 100.0, 2
                ),
                "skewness": round(float(rets.skew()), 3),
                "kurtosis_excess": round(float(rets.kurtosis()), 2),
                "sparkline": sparkline,
            }
        )
    avg_corr = None
    if len(returns_cols) >= 2:
        corr = pd.DataFrame(returns_cols).corr().to_numpy(dtype=float)
        mask = np.triu(np.ones_like(corr, dtype=bool), k=1)
        avg_corr = round(float(np.nanmean(corr[mask])), 3)
    return {
        "preset": req.preset,
        "n_bars": req.n_bars,
        "seed": req.seed,
        "correlation_target": req.correlation,
        "avg_realized_correlation": avg_corr,
        "periods_per_year": int(profile.periods_per_year),
        "symbols": series_stats,
    }


@app.post("/api/synthetic/materialize")
def synthetic_materialize(req: SyntheticMaterializeRequest) -> dict[str, Any]:
    """Genera un dataset sintetico y lo persiste en datos/procesado + metadata."""
    if req.preset not in SYNTHETIC_PRESETS:
        raise HTTPException(status_code=400, detail=f"Preset sintetico desconocido: {req.preset}")
    symbols = [s.strip().upper() for s in req.symbols if s.strip()]
    if not symbols:
        raise HTTPException(status_code=400, detail="Debes indicar al menos un simbolo.")
    for sym in symbols:
        _safe_segment(sym, "symbol")
    root = _get_root()
    proc_dir = root / "datos" / "procesado"
    meta_dir = root / "datos" / "metadata"
    existing = [s for s in symbols if (proc_dir / f"{s}.parquet").exists()]
    if existing and not req.overwrite:
        raise HTTPException(
            status_code=409,
            detail=f"Ya existen datasets para {existing}. Activa overwrite para reemplazarlos.",
        )
    try:
        profile = load_market_profile(req.market_profile, root=root)
        bars = _generate_synthetic(
            symbols,
            market_profile=req.market_profile,
            preset=req.preset,
            n_bars=req.n_bars,
            seed=req.seed,
            correlation=req.correlation,
            profile=profile,
        )
        metas = []
        for sym, df in bars.items():
            _, meta = save_processed_dataset(
                df,
                symbol=sym,
                profile=profile,
                output_dir=proc_dir,
                metadata_dir=meta_dir,
                source_file=f"synthetic:{req.preset}:n={req.n_bars}:seed={req.seed}",
                original_timezone="UTC",
                splits_dividends_adjusted=True,
            )
            metas.append(meta.model_dump())
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "status": "materialized",
        "preset": req.preset,
        "market_profile": req.market_profile,
        "datasets": metas,
    }


@app.get("/api/experiments")
def list_experiments() -> list[dict[str, Any]]:
    root = _get_root()
    reg = ExperimentRegistry(root / "resultados" / "registry.sqlite")
    return list(reversed(reg.list_runs()))


@app.get("/api/experiments/compare")
def compare_experiments(exp_a: str, exp_b: str) -> dict[str, Any]:
    data_a = get_experiment(exp_a)
    data_b = get_experiment(exp_b)

    def _extract(d: dict[str, Any]) -> dict[str, Any]:
        perf = d["metrics"].get("performance", {})
        risk = d["metrics"].get("risk", {})
        ra = d["metrics"].get("risk_adjusted", {})
        dist = d["metrics"].get("distribution_and_trades", {})
        val = d.get("validation", {})
        return {
            "exp_id": d["exp_id"],
            "name": d["config"].get("experiment_name", d["exp_id"]),
            "strategy": d["config"].get("strategy_name", "—"),
            "phase": d["manifest"].get("phase", "dev"),
            "verdict": d["manifest"].get("verdict", "FAIL"),
            "git_commit": d["manifest"].get("git_commit", "no-git"),
            "total_return": perf.get("total_return"),
            "cagr": perf.get("cagr"),
            "sharpe": ra.get("sharpe"),
            "sortino": ra.get("sortino"),
            "psr": ra.get("psr"),
            "max_drawdown": risk.get("max_drawdown_pct"),
            "n_trades": dist.get("n_trades"),
            "win_rate": dist.get("win_rate"),
            "profit_factor": dist.get("profit_factor"),
            "coin_toss_pct": val.get("coin_toss", {}).get("percentile_rank"),
            "pbo": val.get("pbo", {}).get("pbo"),
            "dsr": val.get("dsr", {}).get("dsr"),
            "wf_ratio": val.get("walk_forward", {}).get("oos_is_ratio"),
            "friction_2x_survives": val.get("friction_2x", {}).get("survives"),
        }

    return {"a": _extract(data_a), "b": _extract(data_b)}


@app.get("/api/experiments/{exp_id}")
def get_experiment(exp_id: str) -> dict[str, Any]:
    safe_id = _safe_segment(exp_id, "exp_id")
    root = _get_root()
    exp_dir = (root / "resultados" / safe_id).resolve()
    resultados_root = (root / "resultados").resolve()
    if resultados_root not in exp_dir.parents or not exp_dir.exists():
        raise HTTPException(status_code=404, detail=f"Experimento no encontrado: {safe_id}")

    config = _read_json(exp_dir / "config.json")
    manifest = _read_json(exp_dir / "manifest.json")
    metrics = _read_json(exp_dir / "metricas.json")
    validation = _read_json(exp_dir / "validacion.json")

    charts_dir = exp_dir / "graficos"
    charts: list[dict[str, str]] = []
    if charts_dir.exists():
        for p in sorted(charts_dir.glob("*.png")):
            charts.append(
                {
                    "filename": p.name,
                    "label": CHART_LABELS.get(p.name, p.stem),
                    "category": CHART_CATEGORIES.get(p.name, "performance"),
                    "url": f"/api/experiments/{safe_id}/charts/{p.name}",
                }
            )

    # Serie ligera para el grafico interactivo SVG de equity, drawdown y benchmark
    equity_series: list[dict[str, Any]] = []
    monthly_returns: list[dict[str, Any]] = []
    period_returns_pct: list[float] = []
    benchmark_points: list[dict[str, float]] = []
    eq_path = exp_dir / "equity.parquet"
    if eq_path.exists():
        eq_df = pd.read_parquet(eq_path, engine="pyarrow")
        monthly_returns = _compute_monthly_returns(eq_df)
        bm_eq_series: pd.Series | None = None
        bm_ret_aligned: pd.Series | None = None
        fallback_cap = eq_df["equity"].iloc[0] if len(eq_df) else 100_000.0
        init_cap = float(config.get("initial_capital") or fallback_cap)
        bm_path = exp_dir / "benchmark.parquet"
        if bm_path.exists():
            bm_df = pd.read_parquet(bm_path, engine="pyarrow")
            if "benchmark_returns" in bm_df.columns:
                bm_aligned = bm_df["benchmark_returns"].reindex(eq_df.index).fillna(0.0)
                bm_ret_aligned = bm_aligned.astype(float)
                bm_eq_series = init_cap * (1.0 + bm_aligned).cumprod()
        else:
            bm_sym = str(config.get("benchmark_symbol", "")).strip()
            raw_pq = root / "datos" / "procesado" / f"{bm_sym}.parquet"
            if bm_sym and SAFE_NAME_RE.match(bm_sym) and raw_pq.exists():
                try:
                    raw_bm = load_processed_parquet(raw_pq)
                    bm_ret = raw_bm["close"].pct_change().reindex(eq_df.index).fillna(0.0)
                    bm_ret_aligned = bm_ret.astype(float)
                    bm_eq_series = init_cap * (1.0 + bm_ret).cumprod()
                except Exception:
                    bm_eq_series = None

        if "returns" in eq_df.columns:
            raw_rets = eq_df["returns"].astype(float).dropna()
            ret_idx = _sample_indices(len(raw_rets), 2000)
            period_returns_pct = [
                round(float(raw_rets.iloc[i]) * 100.0, 4) for i in ret_idx
            ]
        if bm_ret_aligned is not None and "returns" in eq_df.columns:
            s_raw = eq_df["returns"].astype(float)
            pairs = pd.DataFrame({"s": s_raw, "b": bm_ret_aligned}).dropna()
            pair_idx = _sample_indices(len(pairs), 1200)
            benchmark_points = [
                {
                    "s": round(float(pairs["s"].iloc[i]) * 100.0, 4),
                    "b": round(float(pairs["b"].iloc[i]) * 100.0, 4),
                }
                for i in pair_idx
            ]

        step = max(1, len(eq_df) // 260)
        sampled_idx = list(range(0, len(eq_df), step))
        if len(eq_df) > 0 and sampled_idx[-1] != len(eq_df) - 1:
            sampled_idx.append(len(eq_df) - 1)
        for pos in sampled_idx:
            ts = eq_df.index[pos]
            row = eq_df.iloc[pos]
            eq_val = float(row["equity"])
            point: dict[str, Any] = {
                "t": ts.strftime("%Y-%m-%d"),
                "equity": round(eq_val, 2),
                "ret_pct": round((eq_val / init_cap - 1.0) * 100.0, 2) if init_cap > 0 else 0.0,
                "drawdown": round(float(row["drawdown"]) * 100.0, 2),
                "exposure": round(float(row.get("exposure_pct", 0.0)) * 100.0, 1),
            }
            if bm_eq_series is not None:
                bm_val = float(bm_eq_series.iloc[pos])
                point["benchmark_equity"] = round(bm_val, 2)
                point["benchmark_ret_pct"] = (
                    round((bm_val / init_cap - 1.0) * 100.0, 2) if init_cap > 0 else 0.0
                )
            equity_series.append(point)

    trades_rows: list[dict[str, Any]] = []
    trades_count = 0
    side_breakdown = _compute_side_breakdown(pd.DataFrame())
    tr_path = exp_dir / "trades.parquet"
    if tr_path.exists():
        tr_df = pd.read_parquet(tr_path, engine="pyarrow")
        trades_count = len(tr_df)
        side_breakdown = _compute_side_breakdown(tr_df)
        tail = tr_df.tail(500).copy()
        for col in ("entry_time", "exit_time"):
            if col in tail.columns:
                tail[col] = tail[col].astype(str).str.slice(0, 16)
        trades_rows = tail.where(pd.notna(tail), None).to_dict(orient="records")

    return {
        "exp_id": safe_id,
        "config": config,
        "manifest": manifest,
        "metrics": metrics,
        "validation": validation,
        "charts": charts,
        "equity_series": equity_series,
        "monthly_returns": monthly_returns,
        "period_returns_pct": period_returns_pct,
        "benchmark_points": benchmark_points,
        "side_breakdown": side_breakdown,
        "trades_count": trades_count,
        "trades": list(reversed(trades_rows)),
    }


@app.get("/api/experiments/{exp_id}/trades.csv", response_class=PlainTextResponse)
def download_trades_csv(exp_id: str) -> PlainTextResponse:
    safe_id = _safe_segment(exp_id, "exp_id")
    root = _get_root()
    exp_dir = (root / "resultados" / safe_id).resolve()
    resultados_root = (root / "resultados").resolve()
    if resultados_root not in exp_dir.parents or not exp_dir.exists():
        raise HTTPException(status_code=404, detail=f"Experimento no encontrado: {safe_id}")
    tr_path = exp_dir / "trades.parquet"
    if not tr_path.exists():
        return PlainTextResponse(
            content="",
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_id}_trades.csv"'},
        )
    tr_df = pd.read_parquet(tr_path, engine="pyarrow")
    csv_text = tr_df.to_csv(index=False)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_id}_trades.csv"'},
    )


@app.get("/api/experiments/{exp_id}/report", response_class=HTMLResponse)
def download_report(exp_id: str) -> HTMLResponse:
    safe_id = _safe_segment(exp_id, "exp_id")
    root = _get_root()
    exp_dir = (root / "resultados" / safe_id).resolve()
    resultados_root = (root / "resultados").resolve()
    if resultados_root not in exp_dir.parents or not exp_dir.exists():
        raise HTTPException(status_code=404, detail=f"Experimento no encontrado: {safe_id}")
    html_content = export_html_report(exp_dir)
    return HTMLResponse(
        content=html_content,
        headers={"Content-Disposition": f'attachment; filename="{safe_id}_reporte.html"'},
    )


@app.get("/api/data/{symbol}/preview")
def preview_dataset(symbol: str) -> dict[str, Any]:
    safe_sym = _safe_segment(symbol.upper(), "symbol")
    root = _get_root()
    pq = (root / "datos" / "procesado" / f"{safe_sym}.parquet").resolve()
    proc_root = (root / "datos" / "procesado").resolve()
    if proc_root not in pq.parents or not pq.exists():
        raise HTTPException(status_code=404, detail=f"Dataset no encontrado: {safe_sym}")
    df = load_processed_parquet(pq)
    head = df.head(5).copy()
    tail = df.tail(5).copy()
    for part in (head, tail):
        part.index = part.index.strftime("%Y-%m-%d %H:%M")
    return {
        "symbol": safe_sym,
        "row_count": len(df),
        "head": head.reset_index().to_dict(orient="records"),
        "tail": tail.reset_index().to_dict(orient="records"),
    }


@app.get("/api/data/{symbol}/detail")
def dataset_detail(symbol: str) -> dict[str, Any]:
    """Ficha completa para el drawer: preview, calidad, huecos, esquema y metadatos."""
    safe_sym = _safe_segment(symbol.upper(), "symbol")
    root = _get_root()
    proc_root = (root / "datos" / "procesado").resolve()
    meta_root = (root / "datos" / "metadata").resolve()
    pq = (proc_root / f"{safe_sym}.parquet").resolve()
    mp = (meta_root / f"{safe_sym}.json").resolve()
    if proc_root not in pq.parents or not pq.exists():
        raise HTTPException(status_code=404, detail=f"Dataset no encontrado: {safe_sym}")
    df = load_processed_parquet(pq)
    meta_obj = None
    metadata: dict[str, Any] = {}
    if mp.exists():
        try:
            meta_obj = read_metadata(mp)
            metadata = meta_obj.model_dump()
        except Exception:
            metadata = {}
    if meta_obj is not None:
        visuals = dict(_dataset_visuals(root, meta_obj, pq))
    else:
        try:
            profile_fallback = load_market_profile("cripto", root=root)
        except Exception:
            profile_fallback = None
        quality = summarize_quality(
            df,
            {"duplicates_removed": 0, "missing_gaps_detected": 0, "outliers_flagged": 0},
            profile_fallback,
        )
        close_tmp = df["close"].astype(float)
        visuals = {
            "source_type": "local",
            "quality": quality,
            "sparkline": _sparkline(close_tmp, 84),
            "coverage_strip": _coverage_strip(df, quality),
            "total_return_pct": None,
            "bars_per_year": getattr(profile_fallback, "periods_per_year", None),
        }
    close = df["close"].astype(float)
    ppy = int(visuals.get("bars_per_year") or 252)
    rets = close.pct_change().dropna()
    vol_ann = float(rets.std(ddof=1) * np.sqrt(ppy) * 100.0) if len(rets) > 1 else 0.0
    peak = close.cummax()
    max_dd = float((close / peak - 1.0).min() * 100.0) if len(close) else 0.0
    total_ret = (
        round((float(close.iloc[-1]) / float(close.iloc[0]) - 1.0) * 100.0, 2)
        if len(close) and float(close.iloc[0]) != 0
        else None
    )
    idx = _sample_indices(len(df), 280)
    series = [
        {
            "t": df.index[i].strftime("%Y-%m-%d"),
            "close": _sig_round(float(close.iloc[i]), 8),
        }
        for i in idx
    ]
    gaps = _gap_rows(df)
    return {
        "symbol": safe_sym,
        "row_count": int(len(df)),
        "metadata": metadata,
        "parquet_exists": True,
        "size_kb": round(pq.stat().st_size / 1024, 1),
        **visuals,
        "series": series,
        "summary": {
            "return_pct": total_ret,
            "volatility_annual_pct": round(vol_ann, 2),
            "max_drawdown_pct": round(max_dd, 2),
            "first_close": _sig_round(float(close.iloc[0]), 8) if len(close) else None,
            "last_close": _sig_round(float(close.iloc[-1]), 8) if len(close) else None,
        },
        "gaps": gaps["gaps"],
        "gaps_total": gaps["total"],
        "schema": _schema_rows(df),
        "head": _records(df.head(6)),
        "tail": _records(df.tail(6)),
    }


@app.post("/api/data/inspect")
async def inspect_uploaded_file(
    file: Annotated[UploadFile, File()],
    source_timezone: Annotated[str, Form()] = "UTC",
    column_map_json: Annotated[str, Form()] = "",
    market: Annotated[str, Form()] = "cripto",
) -> dict[str, Any]:
    """Valida un archivo antes de ingestar sin persistir datos."""
    root = _get_root()
    orig_name = Path(file.filename or "upload.csv").name
    suffix = Path(orig_name).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xls", ".parquet"}:
        raise HTTPException(
            status_code=400, detail=f"Formato no soportado ({suffix}). Usa CSV, XLSX o Parquet."
        )
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo esta vacio.")
    if len(content) > 60 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="El archivo supera el limite de 60 MB.")

    column_map: dict[str, str] | None = None
    if column_map_json.strip():
        try:
            parsed = json.loads(column_map_json)
            if not isinstance(parsed, dict):
                raise ValueError("El mapeo debe ser un objeto JSON.")
            column_map = {
                str(k): str(v) for k, v in parsed.items() if str(k).strip() and str(v).strip()
            }
            if not column_map:
                column_map = None
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"Mapeo de columnas invalido: {exc}"
            ) from exc

    try:
        profile = load_market_profile(market, root=root)
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail=f"Perfil de mercado invalido: {market}"
        ) from exc

    required = {"timestamp", "open", "high", "low", "close"}
    with tempfile.TemporaryDirectory(prefix="lab_inspect_") as td:
        tmp_path = Path(td) / f"inspect{suffix}"
        tmp_path.write_bytes(content)
        try:
            peek = await run_in_threadpool(peek_raw_file, tmp_path)
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"No se pudo leer el archivo: {exc}"
            ) from exc
        suggested = suggest_column_map(peek["columns"])
        base: dict[str, Any] = {
            "ok": False,
            "validated": False,
            "needs_mapping": True,
            "error": "",
            "source_columns": peek["columns"],
            "raw_preview": peek["preview"],
            "raw_rows": peek["total_rows"],
            "suggested_map": suggested,
            "original_filename": orig_name,
            "source_timezone": source_timezone,
        }
        effective_map = column_map if column_map is not None else {
            src: canonical for canonical, src in suggested.items()
        }
        mapped_targets = set(effective_map.values()) if effective_map else set()
        if not required.issubset(mapped_targets):
            missing = sorted(required - mapped_targets)
            base["error"] = (
                "Faltan columnas obligatorias por mapear: " + ", ".join(missing)
                if column_map is not None
                else "No se detectaron automaticamente todas las columnas OHLCV. Revisa el mapeo."
            )
            return base
        try:
            result = await run_in_threadpool(
                inspect_file,
                tmp_path,
                profile,
                column_map=column_map,
                source_timezone=source_timezone,
                splits_dividends_adjusted=True,
            )
        except DataIntegrityError as exc:
            base["error"] = f"Integridad OHLCV: {exc}"
            base["needs_mapping"] = False
            return base
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"No se pudo validar el archivo: {exc}"
            ) from exc
        result.update(
            {
                "needs_mapping": False,
                "validated": True,
                "error": "",
                "source_columns": peek["columns"],
                "raw_preview": peek["preview"],
                "raw_rows": peek["total_rows"],
                "suggested_map": suggested,
                "original_filename": orig_name,
            }
        )
        return result


@app.delete("/api/data/{symbol}")
def delete_dataset(symbol: str) -> dict[str, str]:
    safe_sym = _safe_segment(symbol.upper(), "symbol")
    root = _get_root()
    proc_root = (root / "datos" / "procesado").resolve()
    meta_root = (root / "datos" / "metadata").resolve()
    pq = (proc_root / f"{safe_sym}.parquet").resolve()
    mp = (meta_root / f"{safe_sym}.json").resolve()
    removed = False
    if proc_root in pq.parents and pq.exists():
        pq.unlink()
        removed = True
    if meta_root in mp.parents and mp.exists():
        mp.unlink()
        removed = True
    if not removed:
        raise HTTPException(status_code=404, detail=f"Dataset no encontrado: {safe_sym}")
    return {"status": "deleted", "symbol": safe_sym}


@app.get("/api/experiments/{exp_id}/charts/{filename}")
def get_chart(exp_id: str, filename: str) -> FileResponse:
    safe_id = _safe_segment(exp_id, "exp_id")
    safe_file = _safe_segment(filename, "filename")
    if not safe_file.endswith(".png"):
        raise HTTPException(status_code=400, detail="Solo se sirven archivos PNG.")
    root = _get_root()
    chart_path = (root / "resultados" / safe_id / "graficos" / safe_file).resolve()
    resultados_root = (root / "resultados").resolve()
    if resultados_root not in chart_path.parents or not chart_path.exists():
        raise HTTPException(status_code=404, detail="Grafico no encontrado.")
    return FileResponse(chart_path, media_type="image/png")


@app.post("/api/data/upload")
async def upload_data(
    file: Annotated[UploadFile, File()],
    symbol: Annotated[str, Form()],
    market: Annotated[str, Form()] = "cripto",
    source_timezone: Annotated[str, Form()] = "UTC",
    splits_dividends_adjusted: Annotated[bool, Form()] = True,
    column_map_json: Annotated[str, Form()] = "",
) -> dict[str, Any]:
    root = _get_root()
    safe_symbol = _safe_segment(symbol.upper(), "symbol")
    orig_name = Path(file.filename or "upload.csv").name
    suffix = Path(orig_name).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xls", ".parquet"}:
        raise HTTPException(
            status_code=400, detail=f"Formato no soportado ({suffix}). Usa CSV, XLSX o Parquet."
        )

    column_map: dict[str, str] | None = None
    if column_map_json.strip():
        try:
            parsed = json.loads(column_map_json)
            if not isinstance(parsed, dict):
                raise ValueError("El mapeo debe ser un objeto JSON.")
            column_map = {str(k): str(v) for k, v in parsed.items() if str(k).strip()}
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"Mapeo de columnas invalido: {exc}"
            ) from exc

    raw_dir = root / "datos" / "crudo"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"{safe_symbol}{suffix}"
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo esta vacio.")
    raw_path.write_bytes(content)

    try:
        profile = load_market_profile(market, root=root)
        _, meta = await run_in_threadpool(
            ingest_file,
            raw_path,
            safe_symbol,
            profile,
            root / "datos" / "procesado",
            root / "datos" / "metadata",
            column_map=column_map,
            source_timezone=source_timezone,
            splits_dividends_adjusted=splits_dividends_adjusted,
        )
    except DataIntegrityError as exc:
        raise HTTPException(status_code=400, detail=f"Integridad OHLCV: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _DATASET_VISUAL_CACHE.pop(str(raw_path), None)
    _DATASET_VISUAL_CACHE.pop(str(root / "datos" / "procesado" / f"{safe_symbol}.parquet"), None)
    return {"status": "ingested", "metadata": meta.model_dump()}


@app.post("/api/experiments/run")
async def api_run_experiment(req: RunRequest) -> dict[str, Any]:
    root = _get_root()
    if req.strategy_name not in STRATEGY_REGISTRY:
        raise HTTPException(status_code=400, detail=f"Estrategia desconocida: {req.strategy_name}")

    symbols = [s.strip() for s in req.symbols if s.strip()]
    if not symbols:
        raise HTTPException(status_code=400, detail="Debes indicar al menos un simbolo.")

    cfg = ExperimentConfig(
        experiment_name=req.experiment_name.strip() or "experimento_web",
        hypothesis=req.hypothesis.strip() or "Hipotesis sin descripcion",
        strategy_name=req.strategy_name,
        market_profile=req.market_profile,
        symbols=symbols,
        benchmark_symbol=req.benchmark_symbol.strip() or symbols[0],
        initial_capital=req.initial_capital,
        sizing_mode=req.sizing_mode,  # type: ignore[arg-type]
        risk_fraction_per_trade=req.risk_fraction_per_trade,
        max_positions=req.max_positions,
        max_gross_leverage=req.max_gross_leverage,
        allow_short=req.allow_short,
        holdout_fraction=req.holdout_fraction,
        random_seed=req.random_seed,
        coin_toss_simulations=req.coin_toss_simulations,
        monte_carlo_simulations=req.monte_carlo_simulations,
        walk_forward_splits=req.walk_forward_splits,
        purge_bars=req.purge_bars,
        embargo_bars=req.embargo_bars,
        strategy_params=req.strategy_params,
        pass_fail_criteria=req.pass_fail_criteria,
    )

    if req.synthetic_preset not in SYNTHETIC_PRESETS:
        raise HTTPException(
            status_code=400, detail=f"Preset sintetico desconocido: {req.synthetic_preset}"
        )

    data_source = "local"
    try:
        profile = load_market_profile(cfg.market_profile, root=root)
        if req.mode == "demo":
            bars = _generate_synthetic(
                cfg.symbols,
                market_profile=cfg.market_profile,
                preset=req.synthetic_preset,
                n_bars=req.n_bars_demo,
                seed=cfg.random_seed,
                correlation=req.synthetic_correlation,
                profile=profile,
            )
            data_source = "synthetic"
        else:
            proc_dir = root / "datos" / "procesado"
            required = list(dict.fromkeys([*cfg.symbols, cfg.benchmark_symbol]))
            bars = {}
            missing = []
            for sym in required:
                pq = proc_dir / f"{sym}.parquet"
                if not pq.exists():
                    missing.append(sym)
                else:
                    bars[sym] = load_processed_parquet(pq)
            if missing:
                if not req.auto_fallback_synthetic:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Faltan datos procesados para {missing}. Subelos primero en Datos.",
                    )
                bars = _generate_synthetic(
                    required,
                    market_profile=cfg.market_profile,
                    preset=req.synthetic_preset,
                    n_bars=req.n_bars_demo,
                    seed=cfg.random_seed,
                    correlation=req.synthetic_correlation,
                    profile=profile,
                )
                data_source = "synthetic_fallback"

        out = await run_in_threadpool(
            run_experiment,
            cfg,
            bars,
            profile,
            root_dir=root,
            evaluate_holdout=req.evaluate_holdout,
            data_source=data_source,
        )
    except HoldoutAlreadyUsedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "exp_id": out["exp_id"],
        "verdict": out["verdict"],
        "checks": out["checks"],
        "data_source": out.get("data_source", data_source),
    }


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Inicia el dashboard local en http://127.0.0.1:8000."""
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    run_server()
