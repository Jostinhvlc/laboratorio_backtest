"""Capa 3: Interfaz de estrategias, catalogo y esquemas de parametros."""

from typing import Any

from laboratorio.estrategias.base import Strategy
from laboratorio.estrategias.cruce_medias import CruceMediasStrategy
from laboratorio.estrategias.donchian_breakout import DonchianBreakoutStrategy
from laboratorio.estrategias.reversion_rsi import ReversionRSIStrategy

STRATEGY_REGISTRY: dict[str, type[Strategy]] = {
    "cruce_medias": CruceMediasStrategy,
    "donchian_breakout": DonchianBreakoutStrategy,
    "reversion_rsi": ReversionRSIStrategy,
}

# Metadatos usados por la UI web para renderizar formularios dinamicos y grillas PBO/heatmap
STRATEGY_SCHEMAS: dict[str, dict[str, Any]] = {
    "cruce_medias": {
        "label": "Cruce de medias (SMA)",
        "description": "Tendencia causal mediante cruce SMA rapida/lenta con SL/TP por ATR.",
        "heatmap_axes": ("fast_window", "slow_window"),
        "params": [
            {"key": "fast_window", "label": "SMA rápida", "type": "int", "default": 15, "min": 2},
            {"key": "slow_window", "label": "SMA lenta", "type": "int", "default": 45, "min": 5},
            {"key": "atr_window", "label": "ATR ventana", "type": "int", "default": 14, "min": 2},
            {
                "key": "stop_loss_atr",
                "label": "SL (ATR)",
                "type": "float",
                "default": 2.5,
                "min": 0,
            },
            {
                "key": "take_profit_atr",
                "label": "TP (ATR)",
                "type": "float",
                "default": 4.5,
                "min": 0,
            },
        ],
    },
    "donchian_breakout": {
        "label": "Ruptura Donchian",
        "description": "Trend-following por ruptura de canales N barras (excluye barra actual).",
        "heatmap_axes": ("entry_window", "exit_window"),
        "params": [
            {
                "key": "entry_window",
                "label": "Canal entrada",
                "type": "int",
                "default": 20,
                "min": 2,
            },
            {"key": "exit_window", "label": "Canal salida", "type": "int", "default": 10, "min": 2},
            {"key": "atr_window", "label": "ATR ventana", "type": "int", "default": 14, "min": 2},
            {
                "key": "stop_loss_atr",
                "label": "SL (ATR)",
                "type": "float",
                "default": 2.0,
                "min": 0,
            },
            {
                "key": "take_profit_atr",
                "label": "TP (ATR)",
                "type": "float",
                "default": 0.0,
                "min": 0,
            },
        ],
    },
    "reversion_rsi": {
        "label": "Reversión RSI",
        "description": "Reversión a la media por RSI (sobreventa/sobrecompra).",
        "heatmap_axes": ("rsi_window", "oversold"),
        "params": [
            {"key": "rsi_window", "label": "RSI ventana", "type": "int", "default": 14, "min": 2},
            {"key": "oversold", "label": "Sobreventa", "type": "float", "default": 30.0, "min": 5},
            {
                "key": "overbought",
                "label": "Sobrecompra",
                "type": "float",
                "default": 70.0,
                "min": 55,
            },
            {
                "key": "exit_level",
                "label": "Nivel salida",
                "type": "float",
                "default": 50.0,
                "min": 20,
            },
            {"key": "atr_window", "label": "ATR ventana", "type": "int", "default": 14, "min": 2},
            {
                "key": "stop_loss_atr",
                "label": "SL (ATR)",
                "type": "float",
                "default": 2.5,
                "min": 0,
            },
            {
                "key": "take_profit_atr",
                "label": "TP (ATR)",
                "type": "float",
                "default": 3.0,
                "min": 0,
            },
        ],
    },
}

__all__ = [
    "STRATEGY_REGISTRY",
    "STRATEGY_SCHEMAS",
    "CruceMediasStrategy",
    "DonchianBreakoutStrategy",
    "ReversionRSIStrategy",
    "Strategy",
]
