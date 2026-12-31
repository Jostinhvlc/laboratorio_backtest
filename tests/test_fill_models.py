"""Tests para modelos de fill y slippage."""

from __future__ import annotations

from laboratorio.motor.fill_models import (
    SlippageModel,
    SlippageModelConfig,
    create_fill_model,
    create_importable_fill_model_config,
)


def test_create_fill_model_best_price() -> None:
    """El fill model por defecto es BestPrice (sin slippage)."""
    model = create_fill_model(__import__(
        "laboratorio.motor.fill_models", fromlist=["FillModelConfig"]
    ).FillModelConfig(model_type="best_price"))
    assert model is not None


def test_create_fill_model_probabilistic() -> None:
    """Se puede crear un fill model probabilistico."""
    from laboratorio.motor.fill_models import FillModelConfig

    model = create_fill_model(FillModelConfig(
        model_type="probabilistic",
        prob_fill_on_limit=0.8,
        prob_slippage=0.1,
        random_seed=42,
    ))
    assert model is not None


def test_create_importable_fill_model_config() -> None:
    """Se crea una ImportableFillModelConfig valida."""
    config = create_importable_fill_model_config(
        model_type="probabilistic",
        prob_fill_on_limit=0.9,
    )
    assert config.fill_model_path == "laboratorio.motor.fill_models:create_fill_model"
    assert config.config_path == "laboratorio.motor.fill_models:FillModelConfig"
    assert config.config["model_type"] == "probabilistic"


def test_slippage_model_constant() -> None:
    """Slippage constante calcula bps sobre el precio."""

    model = SlippageModel(SlippageModelConfig(
        model_type="constant",
        slippage_bps=5.0,
    ))
    slippage = model.compute_slippage(price=100.0, quantity=10.0, side="buy")
    assert slippage == 100.0 * 5.0 / 10000.0  # 0.05


def test_slippage_model_volume() -> None:
    """Slippage por volumen escala con participacion."""

    model = SlippageModel(SlippageModelConfig(
        model_type="volume",
        slippage_bps=10.0,
        volume_participation_limit=0.1,
    ))
    # Participacion baja -> slippage proporcional
    slippage_low = model.compute_slippage(
        price=100.0, quantity=1.0, side="buy", volume=1000.0
    )
    # Participacion alta (cercana al limite) -> slippage mayor
    slippage_high = model.compute_slippage(
        price=100.0, quantity=50.0, side="buy", volume=1000.0
    )
    assert slippage_high > slippage_low


def test_slippage_model_volatility() -> None:
    """Slippage por volatilidad escala con vol."""

    model = SlippageModel(SlippageModelConfig(
        model_type="volatility",
        slippage_bps=5.0,
        volatility_lookback=20,
    ))
    slippage_low_vol = model.compute_slippage(
        price=100.0, quantity=10.0, side="buy", volatility=0.01
    )
    slippage_high_vol = model.compute_slippage(
        price=100.0, quantity=10.0, side="buy", volatility=0.05
    )
    assert slippage_high_vol > slippage_low_vol


def test_slippage_model_unknown_type_returns_zero() -> None:
    """Tipo de slippage desconocido retorna cero."""

    model = SlippageModel(SlippageModelConfig(model_type="unknown"))
    slippage = model.compute_slippage(price=100.0, quantity=10.0, side="buy")
    assert slippage == 0.0
