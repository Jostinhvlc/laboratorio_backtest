"""Modelos de fill y slippage parametrizables para backtest y live.

Envuelve los FillModel y SlippageModel de NautilusTrader y añade modelos
personalizados que mapean al modelo de costos del laboratorio
(laboratorio.motor.costos).
"""

from __future__ import annotations

from typing import Any

from nautilus_trader.backtest.config import ImportableFillModelConfig
from nautilus_trader.backtest.models import (
    FillModel,
    OneTickSlippageFillModel,
    ProbabilisticFillModel,
    SizeAwareFillModel,
    VolumeSensitiveFillModel,
)
from nautilus_trader.config import NautilusConfig


class FillModelConfig(NautilusConfig, frozen=True):
    """Configuracion para un FillModel personalizado del laboratorio."""

    model_type: str = "best_price"
    prob_fill_on_limit: float = 1.0
    prob_slippage: float = 0.0
    random_seed: int | None = None


class SlippageModelConfig(NautilusConfig, frozen=True):
    """Configuracion para un SlippageModel personalizado del laboratorio."""

    model_type: str = "constant"  # constant | volume | volatility
    slippage_bps: float = 0.0
    volume_participation_limit: float = 0.1
    volatility_lookback: int = 20


def create_fill_model(
    config: FillModelConfig,
) -> FillModel:
    """Crea un FillModel de NautilusTrader desde la configuracion del laboratorio."""
    if config.model_type == "probabilistic":
        return ProbabilisticFillModel(
            prob_fill_on_limit=config.prob_fill_on_limit,
            prob_slippage=config.prob_slippage,
            random_seed=config.random_seed,
        )
    if config.model_type == "size_aware":
        return SizeAwareFillModel(
            prob_fill_on_limit=config.prob_fill_on_limit,
            prob_slippage=config.prob_slippage,
            random_seed=config.random_seed,
        )
    if config.model_type == "volume_sensitive":
        return VolumeSensitiveFillModel(
            prob_fill_on_limit=config.prob_fill_on_limit,
            prob_slippage=config.prob_slippage,
            random_seed=config.random_seed,
        )
    if config.model_type == "one_tick_slippage":
        return OneTickSlippageFillModel(
            prob_fill_on_limit=config.prob_fill_on_limit,
        )
    # Default: best price fill model (no slippage)
    return FillModel()


def create_importable_fill_model_config(
    model_type: str = "best_price",
    **kwargs: Any,
) -> ImportableFillModelConfig:
    """Crea una ImportableFillModelConfig para uso en BacktestVenueConfig."""
    config = FillModelConfig(model_type=model_type, **kwargs)
    return ImportableFillModelConfig(
        fill_model_path="laboratorio.motor.fill_models:create_fill_model",
        config_path="laboratorio.motor.fill_models:FillModelConfig",
        config=config.dict(),
    )


class SlippageModel:
    """Modelo de slippage personalizado que mapea a bps del laboratorio."""

    def __init__(self, config: SlippageModelConfig) -> None:
        self.config = config

    def compute_slippage(
        self,
        price: float,
        quantity: float,
        side: str,
        volume: float = 0.0,
        volatility: float = 0.0,
    ) -> float:
        """Calcula el costo de slippage en unidades de precio."""
        if self.config.model_type == "constant":
            return price * self.config.slippage_bps / 10000.0
        if self.config.model_type == "volume" and volume > 0:
            participation = quantity / volume
            slippage_bps = self.config.slippage_bps * min(
                participation / self.config.volume_participation_limit, 1.0
            )
            return price * slippage_bps / 10000.0
        if self.config.model_type == "volatility" and volatility > 0:
            slippage_bps = (
                self.config.slippage_bps
                * volatility
                * self.config.volatility_lookback
                / 100.0
            )
            return price * slippage_bps / 10000.0
        return 0.0
