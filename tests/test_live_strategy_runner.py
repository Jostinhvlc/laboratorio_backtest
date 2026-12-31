"""Tests para LiveStrategyRunner y run_live_strategy (sin conexión a venue real)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock, PropertyMock, patch

from laboratorio.config.live_config import LiveConfig
from laboratorio.motor.live_strategy_runner import (
    LiveStrategyRunner,
    run_live_strategy,
)


def test_live_strategy_runner_builds_config() -> None:
    """El runner construye la configuracion del adapter correctamente."""
    config = LiveConfig(
        enabled=True,
        mode="paper",
        venue="SANDBOX",
        venue_type="sandbox",
        initial_capital=100_000.0,
        base_currency="USD",
        max_positions=5,
        max_gross_leverage=Decimal("1.0"),
    )

    mock_strategy = MagicMock()
    mock_strategy.__module__ = "test.module"
    mock_strategy.__class__.__name__ = "TestStrategy"
    mock_strategy.params = {}
    mock_strategy.allow_short = True

    runner = LiveStrategyRunner(config, mock_strategy, ["AAPL", "MSFT"])

    adapter_config = runner._build_adapter_config()
    assert adapter_config.strategy_id == "LAB-LIVE-001"
    assert adapter_config.order_id_tag == "LAB"
    assert adapter_config.instrument_ids == ["AAPL.SANDBOX", "MSFT.SANDBOX"]
    assert adapter_config.bar_types == [
        "AAPL.SANDBOX-1-MINUTE-LAST-EXTERNAL",
        "MSFT.SANDBOX-1-MINUTE-LAST-EXTERNAL",
    ]
    assert adapter_config.initial_capital == 100_000.0
    assert adapter_config.sizing_mode == "compounding"
    assert adapter_config.max_positions == 5
    assert adapter_config.allow_short is True


def test_live_strategy_runner_builds_bar_types() -> None:
    """Los BarType se construyen con el venue correcto."""
    config = LiveConfig(
        enabled=True,
        mode="live",
        venue="IBKR",
        venue_type="ibkr",
        initial_capital=50_000.0,
        base_currency="USD",
        max_positions=3,
        max_gross_leverage=Decimal("2.0"),
    )

    mock_strategy = MagicMock()
    mock_strategy.__module__ = "test.module"
    mock_strategy.__class__.__name__ = "TestStrategy"
    mock_strategy.params = {}
    mock_strategy.allow_short = False

    runner = LiveStrategyRunner(
        config, mock_strategy, ["BTCUSD", "ETHUSD"],
        bar_type_spec="1-DAY-LAST-EXTERNAL",
    )

    adapter_config = runner._build_adapter_config()
    assert adapter_config.instrument_ids == ["BTCUSD.IBKR", "ETHUSD.IBKR"]
    assert adapter_config.bar_types == [
        "BTCUSD.IBKR-1-DAY-LAST-EXTERNAL",
        "ETHUSD.IBKR-1-DAY-LAST-EXTERNAL",
    ]
    assert adapter_config.max_gross_leverage == 2.0
    assert adapter_config.allow_short is False


def test_run_live_strategy_placeholder() -> None:
    """run_live_strategy es importable y tiene la firma correcta."""

    assert callable(run_live_strategy)
    import inspect

    sig = inspect.signature(run_live_strategy)
    params = list(sig.parameters.keys())
    assert "config" in params
    assert "lab_strategy" in params
    assert "symbols" in params
    assert "bar_type_spec" in params


def test_run_live_strategy_with_mocked_engine() -> None:
    """run_live_strategy llama a engine.connect y add_strategy cuando se mockea."""
    config = LiveConfig(
        enabled=True,
        mode="paper",
        venue="SANDBOX",
        venue_type="sandbox",
        initial_capital=100_000.0,
        base_currency="USD",
        max_positions=5,
        max_gross_leverage=Decimal("1.0"),
    )

    mock_strategy = MagicMock()
    mock_strategy.__module__ = "test.module"
    mock_strategy.__class__.__name__ = "TestStrategy"
    mock_strategy.params = {}
    mock_strategy.allow_short = True

    # Mockear NautilusLiveEngine para no conectar a venue real
    with patch(
        "laboratorio.motor.live_strategy_runner.NautilusLiveEngine"
    ) as mock_engine_cls:
        mock_engine = MagicMock()
        # is_connected devuelve True la primera vez, False despues (para salir del bucle)
        type(mock_engine).is_connected = PropertyMock(side_effect=[True, False])
        mock_engine_cls.return_value = mock_engine

        runner = LiveStrategyRunner(config, mock_strategy, ["AAPL"])
        runner.start()

        # Verificar que se llamo a connect y add_strategy
        mock_engine.connect.assert_called_once_with(["AAPL"])
        mock_engine.add_strategy.assert_called_once()
        mock_engine.disconnect.assert_called_once()
