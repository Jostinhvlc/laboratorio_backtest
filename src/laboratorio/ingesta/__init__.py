"""Capa 1: Ingesta, validacion de integridad y normalizacion de datos OHLCV."""

from laboratorio.ingesta.loader import (
    align_series_calendar,
    ingest_file,
    load_processed_parquet,
    save_processed_dataset,
    validate_ohlcv,
)
from laboratorio.ingesta.sintetica import (
    SYNTHETIC_PRESETS,
    generate_multi_asset_dataset,
    generate_synthetic_ohlcv,
    synthetic_freq_for_profile,
)

__all__ = [
    "SYNTHETIC_PRESETS",
    "align_series_calendar",
    "generate_multi_asset_dataset",
    "generate_synthetic_ohlcv",
    "ingest_file",
    "load_processed_parquet",
    "save_processed_dataset",
    "synthetic_freq_for_profile",
    "validate_ohlcv",
]
