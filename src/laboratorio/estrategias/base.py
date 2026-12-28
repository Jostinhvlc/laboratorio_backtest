"""Clase base abstracta para estrategias estrictamente causales."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import pandas as pd

from laboratorio.schemas import Signal


class Strategy(ABC):
    """Toda estrategia transforma OHLCV historico en senales causales (cierre de barra t)."""

    def __init__(self, params: dict[str, Any] | None = None, allow_short: bool = True) -> None:
        self.params: dict[str, Any] = dict(params or {})
        self.allow_short = allow_short

    @abstractmethod
    def generate_signals(self, bars_by_symbol: dict[str, pd.DataFrame]) -> list[Signal]:
        """Genera lista de senales ordenadas por timestamp.

        REGLA: la senal con timestamp=t SOLO puede depender de datos <= t.
        """
