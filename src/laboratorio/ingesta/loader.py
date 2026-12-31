"""Lectura, mapeo de columnas, validacion OHLCV, UTC y almacenamiento Parquet."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from laboratorio.config import sha256_file
from laboratorio.schemas import MarketProfile, SourceMetadata

__all__ = [
    "DataIntegrityError",
    "align_series_calendar",
    "compute_coverage",
    "ingest_file",
    "inspect_file",
    "load_processed_parquet",
    "peek_raw_file",
    "read_metadata",
    "save_processed_dataset",
    "suggest_column_map",
    "summarize_quality",
    "validate_ohlcv",
]

COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "timestamp": ("timestamp", "datetime", "date", "time", "fecha", "hora", "ts"),
    "open": ("open", "apertura", "o"),
    "high": ("high", "maximo", "max", "h"),
    "low": ("low", "minimo", "min", "l"),
    "close": ("close", "cierre", "adj close", "adj_close", "c"),
    "volume": ("volume", "volumen", "vol", "v"),
}


class DataIntegrityError(ValueError):
    """Error lanzado cuando un archivo OHLCV viola reglas basicas de integridad."""


def _read_raw_file(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        # Autodeteccion de delimitador (',' vs ';' vs '\t') habitual en archivos de Excel europeos
        return pd.read_csv(path, sep=None, engine="python")
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path)
    if suffix == ".parquet":
        return pd.read_parquet(path)
    raise ValueError(f"Formato no soportado: {suffix}. Usa CSV, XLSX o Parquet.")


def _map_columns(df: pd.DataFrame, column_map: dict[str, str] | None = None) -> pd.DataFrame:
    if column_map:
        renamed = df.rename(columns=column_map)
    else:
        lower_lookup = {str(col).strip().lower(): col for col in df.columns}
        rename_dict: dict[str, str] = {}
        for canonical, aliases in COLUMN_ALIASES.items():
            for alias in aliases:
                if alias in lower_lookup:
                    rename_dict[lower_lookup[alias]] = canonical
                    break
        renamed = df.rename(columns=rename_dict)

    required = ["timestamp", "open", "high", "low", "close"]
    missing = [col for col in required if col not in renamed.columns]
    if missing:
        raise DataIntegrityError(
            f"Faltan columnas requeridas {missing}. Columnas encontradas: {list(df.columns)}"
        )

    if "volume" not in renamed.columns:
        renamed = renamed.copy()
        renamed["volume"] = 0.0

    return renamed[["timestamp", "open", "high", "low", "close", "volume"]].copy()


def validate_ohlcv(
    df: pd.DataFrame,
    *,
    allow_negative_prices: bool = False,
    outlier_zscore: float = 12.0,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Valida integridad OHLCV, elimina duplicados y detecta outliers/gaps."""
    clean = df.copy()
    if not isinstance(clean.index, pd.DatetimeIndex):
        raise DataIntegrityError("El DataFrame debe estar indexado por DatetimeIndex en UTC.")

    if clean.index.tz is None:
        raise DataIntegrityError("El DatetimeIndex debe incluir zona horaria (UTC).")

    clean = clean.sort_index()
    before_dups = len(clean)
    clean = clean[~clean.index.duplicated(keep="last")]
    duplicates_removed = before_dups - len(clean)

    for col in ("open", "high", "low", "close", "volume"):
        clean[col] = pd.to_numeric(clean[col], errors="coerce")

    if clean[["open", "high", "low", "close"]].isna().any().any():
        raise DataIntegrityError("Se detectaron valores nulos/no numericos en OHLC.")

    if clean["volume"].isna().any():
        clean["volume"] = clean["volume"].fillna(0.0)

    if (clean["volume"] < 0).any():
        raise DataIntegrityError("Se detecto volumen negativo.")

    if not allow_negative_prices and (clean[["open", "high", "low", "close"]] <= 0).any().any():
        raise DataIntegrityError("Se detectaron precios <= 0.")

    bad_hl = clean["high"] < clean["low"]
    bad_ho = clean["high"] < clean[["open", "close"]].max(axis=1)
    bad_lo = clean["low"] > clean[["open", "close"]].min(axis=1)
    invalid_bars = int((bad_hl | bad_ho | bad_lo).sum())
    if invalid_bars > 0:
        raise DataIntegrityError(
            f"Se detectaron {invalid_bars} velas imposibles (high<low o close/open fuera de rango)."
        )

    # Deteccion de gaps usando la mediana de la diferencia temporal
    missing_gaps = 0
    if len(clean) > 2:
        diffs = clean.index.to_series().diff().dropna()
        median_step = diffs.median()
        if pd.notna(median_step) and median_step > pd.Timedelta(0):
            missing_gaps = int((diffs > median_step * 2.5).sum())

    # Deteccion informativa de outliers (no altera precios)
    outliers_flagged = 0
    if len(clean) > 10:
        log_ret = np.log(clean["close"] / clean["close"].shift(1)).dropna()
        mad = float(np.median(np.abs(log_ret - np.median(log_ret))))
        if mad > 0:
            robust_z = np.abs(0.6745 * (log_ret - np.median(log_ret)) / mad)
            outliers_flagged = int((robust_z > outlier_zscore).sum())

    stats = {
        "duplicates_removed": duplicates_removed,
        "missing_gaps_detected": missing_gaps,
        "outliers_flagged": outliers_flagged,
    }
    return clean, stats


def compute_coverage(df: pd.DataFrame, profile: MarketProfile | None = None) -> dict[str, float]:
    """Cobertura temporal estimada segun calendario del mercado (o paso mediano)."""
    n = len(df)
    if n == 0:
        return {"expected_bars": 0, "coverage_pct": 0.0, "span_days": 0.0}
    start, end = df.index[0], df.index[-1]
    span_days = float((end - start).total_seconds() / 86400.0)
    calendar = (getattr(profile, "calendar", "") or "").lower()
    expected: int | None = None
    if calendar.startswith("crypto"):
        expected = int(round(span_days)) + 1
    elif calendar.startswith(("weekdays", "fx", "exchange")):
        try:
            expected = len(pd.bdate_range(start.normalize(), end.normalize()))
        except Exception:
            expected = None
    if expected is None:
        diffs = df.index.to_series().diff().dropna()
        diffs = diffs[diffs > pd.Timedelta(0)]
        if len(diffs) > 0:
            median_step = diffs.median()
            if pd.notna(median_step) and median_step > pd.Timedelta(0):
                expected = int(round(float((end - start) / median_step))) + 1
    if expected is None or expected <= 0:
        expected = n
    coverage = min(100.0, n / expected * 100.0)
    return {
        "expected_bars": int(max(expected, n)),
        "coverage_pct": round(float(coverage), 1),
        "span_days": round(span_days, 1),
    }


def summarize_quality(
    df: pd.DataFrame,
    stats: dict[str, int],
    profile: MarketProfile | None = None,
) -> dict[str, object]:
    """Puntaje de calidad 0-100, grado A-D y avisos accionables del dataset."""
    n = max(len(df), 1)
    gaps = int(stats.get("missing_gaps_detected", 0))
    dups = int(stats.get("duplicates_removed", 0))
    outliers = int(stats.get("outliers_flagged", 0))
    zero_vol = int((df["volume"] <= 0).sum()) if "volume" in df.columns and len(df) else 0
    cov = compute_coverage(df, profile)
    coverage_pct = float(cov["coverage_pct"])

    score = 100.0
    score -= min(35.0, max(0.0, 100.0 - coverage_pct) * 1.2)
    score -= min(20.0, float(dups) * 1.5)
    score -= min(15.0, outliers / n * 100.0 * 1.5)
    score -= min(15.0, gaps / n * 100.0 * 2.0)
    score -= min(10.0, zero_vol / n * 100.0 * 1.0)
    score = round(max(0.0, min(100.0, score)), 1)
    grade = "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 60 else "D"

    issues: list[dict[str, object]] = []
    if dups > 0:
        issues.append(
            {
                "code": "duplicates",
                "label": "Duplicados eliminados",
                "count": dups,
                "severity": "warn",
            }
        )
    if gaps > 0:
        issues.append(
            {"code": "gaps", "label": "Huecos temporales", "count": gaps, "severity": "warn"}
        )
    if coverage_pct < 97.0:
        issues.append(
            {
                "code": "coverage",
                "label": "Cobertura incompleta",
                "count": round(100.0 - coverage_pct, 1),
                "severity": "fail" if coverage_pct < 85.0 else "warn",
            }
        )
    if outliers > 0:
        issues.append(
            {
                "code": "outliers",
                "label": "Outliers (z robusto)",
                "count": outliers,
                "severity": "info",
            }
        )
    if zero_vol > 0:
        issues.append(
            {
                "code": "zero_volume",
                "label": "Barras sin volumen",
                "count": zero_vol,
                "severity": "warn" if zero_vol / n > 0.02 else "info",
            }
        )
    return {
        "quality_score": score,
        "quality_grade": grade,
        "issues": issues,
        "zero_volume_bars": zero_vol,
        **cov,
    }


def _load_ohlcv_file(
    raw_path: Path,
    *,
    column_map: dict[str, str] | None,
    source_timezone: str,
) -> pd.DataFrame:
    raw_df = _read_raw_file(raw_path)
    mapped = _map_columns(raw_df, column_map=column_map)
    ts = pd.to_datetime(mapped["timestamp"], errors="coerce")
    if ts.isna().any():
        raise DataIntegrityError("Se detectaron fechas invalidas en la columna timestamp.")
    if ts.dt.tz is None:
        ts = ts.dt.tz_localize(source_timezone).dt.tz_convert("UTC")
    else:
        ts = ts.dt.tz_convert("UTC")
    mapped = mapped.drop(columns=["timestamp"])
    mapped.index = pd.DatetimeIndex(ts, name="timestamp")
    return mapped


def ingest_file(
    raw_path: str | Path,
    symbol: str,
    profile: MarketProfile,
    output_dir: str | Path,
    metadata_dir: str | Path,
    *,
    column_map: dict[str, str] | None = None,
    source_timezone: str = "UTC",
    splits_dividends_adjusted: bool = True,
    allow_negative_prices: bool = False,
) -> tuple[pd.DataFrame, SourceMetadata]:
    """Ingesta un archivo local, valida OHLCV, guarda Parquet y metadata JSON."""
    raw_path = Path(raw_path)
    out_dir = Path(output_dir)
    meta_dir = Path(metadata_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_dir.mkdir(parents=True, exist_ok=True)

    mapped = _load_ohlcv_file(
        raw_path, column_map=column_map, source_timezone=source_timezone
    )
    return save_processed_dataset(
        mapped,
        symbol=symbol,
        profile=profile,
        output_dir=out_dir,
        metadata_dir=meta_dir,
        source_file=str(raw_path),
        original_timezone=source_timezone,
        splits_dividends_adjusted=splits_dividends_adjusted,
        allow_negative_prices=allow_negative_prices,
    )


def peek_raw_file(raw_path: str | Path, max_rows: int = 8) -> dict[str, object]:
    """Devuelve columnas y primeras filas de un archivo crudo sin validar OHLCV."""
    raw = _read_raw_file(Path(raw_path))
    columns = [str(c) for c in raw.columns]
    head = raw.head(max_rows).copy()
    for col in head.columns:
        head[col] = head[col].map(
            lambda v: None
            if pd.isna(v)
            else v.isoformat()
            if hasattr(v, "isoformat")
            else v.item()
            if hasattr(v, "item")
            else v
        )
    return {
        "columns": columns,
        "preview": head.to_dict(orient="records"),
        "total_rows": int(len(raw)),
    }


def suggest_column_map(columns: list[str]) -> dict[str, str]:
    """Sugiere mapeo canonico -> columna origen usando alias habituales."""
    lower_lookup = {str(col).strip().lower(): str(col) for col in columns}
    out: dict[str, str] = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in lower_lookup:
                out[canonical] = lower_lookup[alias]
                break
    return out


def inspect_file(
    raw_path: str | Path,
    profile: MarketProfile,
    *,
    column_map: dict[str, str] | None = None,
    source_timezone: str = "UTC",
    splits_dividends_adjusted: bool = True,
    allow_negative_prices: bool = False,
) -> dict[str, object]:
    """Valida un archivo sin persistirlo y devuelve diagnostico previo a la ingesta."""
    raw_path = Path(raw_path)
    raw_preview = _read_raw_file(raw_path)
    source_columns = [str(c) for c in raw_preview.columns]
    mapped = _load_ohlcv_file(
        raw_path, column_map=column_map, source_timezone=source_timezone
    )
    clean_df, stats = validate_ohlcv(mapped, allow_negative_prices=allow_negative_prices)
    quality = summarize_quality(clean_df, stats, profile)
    head = clean_df.head(5).copy()
    head.index = head.index.strftime("%Y-%m-%d %H:%M")
    return {
        "ok": True,
        "rows": int(len(clean_df)),
        "source_columns": source_columns,
        "columns": [str(c) for c in clean_df.columns],
        "start_utc": clean_df.index[0].isoformat(),
        "end_utc": clean_df.index[-1].isoformat(),
        "original_timezone": source_timezone,
        "splits_dividends_adjusted": splits_dividends_adjusted,
        "profile": profile.name,
        "periods_per_year": profile.periods_per_year,
        "stats": stats,
        "quality": quality,
        "sample_head": head.reset_index().to_dict(orient="records"),
    }


def save_processed_dataset(
    df: pd.DataFrame,
    symbol: str,
    profile: MarketProfile,
    output_dir: str | Path,
    metadata_dir: str | Path,
    *,
    source_file: str,
    original_timezone: str = "UTC",
    splits_dividends_adjusted: bool = True,
    allow_negative_prices: bool = False,
) -> tuple[pd.DataFrame, SourceMetadata]:
    """Valida, persiste Parquet normalizado en UTC y escribe su metadata SHA-256."""
    out_dir = Path(output_dir)
    meta_dir = Path(metadata_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_dir.mkdir(parents=True, exist_ok=True)

    clean_df, stats = validate_ohlcv(df, allow_negative_prices=allow_negative_prices)

    parquet_path = out_dir / f"{symbol}.parquet"
    clean_df.to_parquet(parquet_path, engine="pyarrow")
    file_hash = sha256_file(parquet_path)

    meta = SourceMetadata(
        symbol=symbol,
        source_file=source_file,
        market=profile.name,
        frequency=profile.frequency,
        periods_per_year=profile.periods_per_year,
        original_timezone=original_timezone,
        price_type=profile.price_type,
        currency=profile.base_currency,
        includes_delisted=profile.includes_delisted,
        splits_dividends_adjusted=splits_dividends_adjusted,
        row_count=len(clean_df),
        start_utc=clean_df.index[0].isoformat(),
        end_utc=clean_df.index[-1].isoformat(),
        duplicates_removed=stats["duplicates_removed"],
        missing_gaps_detected=stats["missing_gaps_detected"],
        outliers_flagged=stats["outliers_flagged"],
        sha256=file_hash,
        ingested_at_utc=datetime.now(UTC).isoformat(),
    )

    meta_path = meta_dir / f"{symbol}.json"
    meta_path.write_text(meta.model_dump_json(indent=2), encoding="utf-8")
    return clean_df, meta


def load_processed_parquet(path: str | Path) -> pd.DataFrame:
    """Carga un Parquet normalizado verificando indice UTC ascendente."""
    df = pd.read_parquet(path, engine="pyarrow")
    if not isinstance(df.index, pd.DatetimeIndex):
        if "timestamp" in df.columns:
            df = df.set_index("timestamp")
        else:
            raise DataIntegrityError("Parquet procesado sin DatetimeIndex.")
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    else:
        df.index = df.index.tz_convert("UTC")
    return df.sort_index()


def align_series_calendar(
    strategy_returns: pd.Series,
    benchmark_returns: pd.Series,
    *,
    method: str = "inner",
) -> tuple[pd.Series, pd.Series]:
    """Alinea dos series de retornos por calendario (por defecto interseccion estricta)."""
    if method != "inner":
        raise ValueError("Solo se soporta method='inner' para evitar inventar retornos.")
    left = strategy_returns.copy()
    right = benchmark_returns.copy()
    if left.index.tz is None:
        left.index = left.index.tz_localize("UTC")
    else:
        left.index = left.index.tz_convert("UTC")
    if right.index.tz is None:
        right.index = right.index.tz_localize("UTC")
    else:
        right.index = right.index.tz_convert("UTC")
    aligned = pd.concat([left.rename("strategy"), right.rename("benchmark")], axis=1, join="inner")
    aligned = aligned.dropna()
    return aligned["strategy"], aligned["benchmark"]


def read_metadata(path: str | Path) -> SourceMetadata:
    """Lee un archivo metadata JSON generado por ingest_file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return SourceMetadata.model_validate(data)
