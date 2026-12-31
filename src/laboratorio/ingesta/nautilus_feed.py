"""Adaptador de datos: Parquet propio -> NautilusTrader DataEngine/InstrumentCatalog."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pandas as pd

try:  # pragma: no cover - depende del entorno de ejecucion
    from nautilus_trader.model.data import Bar, BarType
    from nautilus_trader.model.instruments import (
        Equity,
        Instrument,
    )

    NAUTILUS_AVAILABLE = True
except ImportError:  # pragma: no cover - entorno sin nautilus_trader (p. ej. Vercel)
    Bar = Any  # type: ignore[misc,assignment]
    BarType = Any  # type: ignore[misc,assignment]
    Equity = Any  # type: ignore[misc,assignment]
    Instrument = Any  # type: ignore[misc,assignment]
    NAUTILUS_AVAILABLE = False

from laboratorio.schemas import MarketProfile


def _price_precision(tick_size: float) -> int:
    """Deriva la precision decimal de precios a partir del tick size."""
    d = Decimal(str(tick_size))
    return -d.as_tuple().exponent if d.as_tuple().exponent < 0 else 0


def _instrument_from_profile(
    symbol: str,
    profile: MarketProfile,
    venue: str = "LAB",
) -> Instrument:
    """Construye un Instrument de Nautilus a partir de un MarketProfile del laboratorio.

    Se usa Equity como tipo base para todos los activos; el motor de backtest de
    Nautilus trata los instrumentos de forma generica para fines de backtesting.
    """
    if not NAUTILUS_AVAILABLE:
        # Sustituto ligero cuando nautilus_trader no esta instalado (serverless).
        return {  # type: ignore[return-value]
            "id": f"{symbol}.{venue}",
            "raw_symbol": symbol,
            "currency": profile.base_currency,
        }

    price_precision = _price_precision(profile.tick_size)

    instrument = Equity.from_dict({
        "id": f"{symbol}.{venue}",
        "raw_symbol": symbol,
        "currency": profile.base_currency,
        "price_precision": price_precision,
        "price_increment": str(profile.tick_size),
        "lot_size": str(profile.step_size),
        "ts_event": 0,
        "ts_init": 0,
        "margin_init": "1.0",
        "margin_maint": "0.5",
        "max_quantity": "1000000000",
        "min_quantity": str(profile.step_size),
        "info": {},
    })

    return instrument


def build_instrument_catalog(
    symbols: list[str],
    market_profiles: dict[str, MarketProfile],
    venue: str = "LAB",
) -> dict[str, Instrument]:
    """Mapea MarketProfile del laboratorio a Instrument de Nautilus.

    Retorna un dict symbol -> Instrument listo para engine.add_instrument().
    """
    catalog: dict[str, Instrument] = {}
    for symbol in symbols:
        profile = market_profiles[symbol]
        catalog[symbol] = _instrument_from_profile(symbol, profile, venue=venue)
    return catalog


def build_nautilus_bars(
    bars_by_symbol: dict[str, pd.DataFrame],
    instrument_catalog: dict[str, Instrument],
    venue: str = "LAB",
) -> dict[str, list[Bar]]:
    """Convierte DataFrames UTC (open/high/low/close/volume) a lista de Bar de Nautilus.

    Cada DataFrame debe tener indice DatetimeIndex en UTC y columnas:
    open, high, low, close, volume.
    """
    bars_by_symbol_nautilus: dict[str, list[Bar]] = {}

    for symbol, df in bars_by_symbol.items():
        instrument = instrument_catalog[symbol]
        bar_type = BarType.from_str(
            f"{instrument.id}-1-DAY-LAST-EXTERNAL"
        )
        # Detectar la frecuencia real para el BarSpecification
        if len(df) > 1:
            idx = df.index
            diffs = idx.to_series().diff().dropna()
            if len(diffs) > 0:
                mode_diff = diffs.mode()
                if len(mode_diff) > 0:
                    td = mode_diff.iloc[0]
                    total_seconds = td.total_seconds()
                    if total_seconds >= 86400:
                        spec = "1-DAY-LAST-EXTERNAL"
                    elif total_seconds >= 3600:
                        spec = f"{int(total_seconds // 3600)}-HOUR-LAST-EXTERNAL"
                    elif total_seconds >= 60:
                        spec = f"{int(total_seconds // 60)}-MINUTE-LAST-EXTERNAL"
                    else:
                        spec = "1-SECOND-LAST-EXTERNAL"
                else:
                    spec = "1-DAY-LAST-EXTERNAL"
            else:
                spec = "1-DAY-LAST-EXTERNAL"
        else:
            spec = "1-DAY-LAST-EXTERNAL"

        bar_type = BarType.from_str(f"{instrument.id}-{spec}")

        bars: list[Bar] = []
        for ts, row in df.iterrows():
            ts_nanos = int(ts.timestamp() * 1_000_000_000)
            bars.append(
                Bar(
                    bar_type=bar_type,
                    open=instrument.make_price(float(row["open"])),
                    high=instrument.make_price(float(row["high"])),
                    low=instrument.make_price(float(row["low"])),
                    close=instrument.make_price(float(row["close"])),
                    volume=instrument.make_qty(float(row.get("volume", 0.0))),
                    ts_event=ts_nanos,
                    ts_init=ts_nanos,
                )
            )
        bars_by_symbol_nautilus[symbol] = bars

    return bars_by_symbol_nautilus


def nautilus_timestamp_to_datetime(ts_nanos: int) -> datetime:
    """Convierte timestamp en nanosegundos (Nautilus) a datetime UTC."""
    return datetime.fromtimestamp(ts_nanos / 1_000_000_000, tz=UTC)
