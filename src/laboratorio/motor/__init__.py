"""Capa 2: Motor de backtesting multi-activo, ejecucion live/paper y modelo de costos."""

from __future__ import annotations

from typing import Any

from laboratorio.motor.backtester import BacktestEngine
from laboratorio.motor.costos import (
    compute_carry_cost,
    compute_commission,
    compute_execution_price,
    round_quantity,
)
from laboratorio.motor.nautilus_engine import NautilusBacktestEngine

__all__ = [
    "BacktestEngine",
    "NautilusBacktestEngine",
    "NautilusLiveEngine",
    "LiveStrategyRunner",
    "run_live_strategy",
    "compute_carry_cost",
    "compute_commission",
    "compute_execution_price",
    "round_quantity",
]


def __getattr__(name: str) -> Any:
    """Lazy import de clases live para evitar dependencia de ibapi."""
    if name == "NautilusLiveEngine":
        from laboratorio.motor.live_engine import NautilusLiveEngine

        return NautilusLiveEngine
    if name == "LiveStrategyRunner":
        from laboratorio.motor.live_strategy_runner import LiveStrategyRunner

        return LiveStrategyRunner
    if name == "run_live_strategy":
        from laboratorio.motor.live_strategy_runner import run_live_strategy

        return run_live_strategy
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
