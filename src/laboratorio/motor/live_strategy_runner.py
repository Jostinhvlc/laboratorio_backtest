"""Puente entre estrategias del laboratorio y NautilusLiveEngine para ejecucion
automatica live/paper.

Permite ejecutar una estrategia del laboratorio (CruceMediasStrategy, DonchianBreakoutStrategy,
ReversionRSIStrategy, etc.) en modo paper o live conectada a un venue real (IBKR, Sandbox).

El flujo es:
    1. NautilusLiveEngine se conecta al venue (Sandbox o IBKR)
    2. NautilusStrategyAdapter envuelve la estrategia del laboratorio
    3. El adapter se registra como estrategia en el TradingNode de Nautilus
    4. El nodo despacha barras de mercado al adapter (on_bar)
    5. El adapter genera Signal del laboratorio y las traduce a OrderRequest
    6. Las ordenes se envian automaticamente al venue via submit_order()
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from typing import Any

from laboratorio.config.live_config import LiveConfig
from laboratorio.estrategias.base import Strategy as LabStrategy
from laboratorio.estrategias.nautilus_adapter import (
    NautilusStrategyAdapter,
    NautilusStrategyConfig,
)
from laboratorio.motor.live_engine import NautilusLiveEngine

logger = logging.getLogger(__name__)


class LiveStrategyRunner:
    """Ejecuta una estrategia del laboratorio en modo live/paper conectada a un venue.

    Gestiona el ciclo de vida completo:
      - Conectar al venue (Sandbox o IBKR)
      - Instanciar la estrategia del laboratorio
      - Envolverla en NautilusStrategyAdapter
      - Registrar el adapter en el TradingNode
      - Mantener la ejecución hasta interrupción (Ctrl+C)
      - Desconectar limpiamente al salir
    """

    def __init__(
        self,
        config: LiveConfig,
        lab_strategy: LabStrategy,
        symbols: list[str],
        bar_type_spec: str = "1-MINUTE-LAST-EXTERNAL",
    ) -> None:
        self.config = config
        self.lab_strategy = lab_strategy
        self.symbols = list(symbols)
        self.bar_type_spec = bar_type_spec
        self._engine: NautilusLiveEngine | None = None
        self._adapter: NautilusStrategyAdapter | None = None
        self._running = False

    def _build_bar_types(self) -> list[str]:
        """Construye la lista de BarType strings para suscripcion."""
        venue = self.config.venue
        return [f"{sym}.{venue}-{self.bar_type_spec}" for sym in self.symbols]

    def _build_instrument_ids(self) -> list[str]:
        """Construye la lista de instrument_ids para el adapter."""
        venue = self.config.venue
        return [f"{sym}.{venue}" for sym in self.symbols]

    def _build_adapter_config(self) -> NautilusStrategyConfig:
        """Construye la configuracion de NautilusStrategyConfig."""
        return NautilusStrategyConfig(
            strategy_id="LAB-LIVE-001",
            order_id_tag="LAB",
            instrument_ids=self._build_instrument_ids(),
            bar_types=self._build_bar_types(),
            initial_capital=self.config.initial_capital,
            sizing_mode=self.config.sizing_mode,
            risk_fraction_per_trade=self.config.risk_fraction_per_trade,
            max_positions=self.config.max_positions,
            max_gross_leverage=self.config.max_gross_leverage,
            allow_short=getattr(self.lab_strategy, "allow_short", True),
            fx_rates={},
            lab_strategy_module=self.lab_strategy.__module__,
            lab_strategy_class=self.lab_strategy.__class__.__name__,
            lab_strategy_params=dict(getattr(self.lab_strategy, "params", {}) or {}),
        )

    def start(self) -> None:
        """Inicia el corredor de estrategia live/paper.

        Se ejecuta bloqueante hasta que se reciba Ctrl+C (SIGINT/SIGTERM).
        """
        if self._running:
            logger.warning("El corredor ya esta en ejecucion.")
            return

        self._running = True

        try:
            # 1) Crear y conectar el motor live
            self._engine = NautilusLiveEngine(self.config)
            logger.info(
                "Conectando al venue %s (modo=%s)...",
                self.config.venue,
                self.config.mode,
            )
            self._engine.connect(self.symbols)

            # 2) Crear el adapter de estrategia
            adapter_config = self._build_adapter_config()
            self._adapter = NautilusStrategyAdapter(adapter_config)

            # 3) Registrar el adapter como estrategia en el TradingNode
            self._engine.add_strategy(self._adapter)
            logger.info("Estrategia registrada en el nodo de ejecución.")

            # 4) Registrar callbacks para monitoreo
            self._engine.on_order(self._on_order_event)
            self._engine.on_fill(self._on_fill_event)
            self._engine.on_position(self._on_position_event)

            logger.info(
                "Estrategia %s en ejecución sobre %s (modo=%s). Presiona Ctrl+C para detener.",
                self.lab_strategy.__class__.__name__,
                ", ".join(self.symbols),
                self.config.mode,
            )

            # 5) Bucle principal: mantener vivo hasta interrupción
            self._install_signal_handlers()
            while self._running and self._engine.is_connected:
                time.sleep(1.0)

                # Log estado periodico cada 30 segundos
                positions = self._engine.get_positions()
                if positions:
                    logger.info("Posiciones abiertas: %d", len(positions))

        except KeyboardInterrupt:
            logger.info("\nInterrumpido por el usuario (Ctrl+C).")
        except Exception as exc:
            logger.exception("Error durante la ejecución: %s", exc)
            raise
        finally:
            self.stop()

    def stop(self) -> None:
        """Detiene el corredor y desconecta del venue."""
        if not self._running:
            return

        self._running = False

        if self._engine is not None:
            try:
                self._engine.disconnect()
            except Exception as exc:
                logger.error("Error desconectando: %s", exc)

        self._engine = None
        self._adapter = None
        logger.info("Corredor detenido y desconectado.")

    # ------------------------------------------------------------------
    # Callbacks de monitoreo
    # ------------------------------------------------------------------

    def _on_order_event(self, order: Any) -> None:
        """Callback cuando cambia el estado de una orden."""
        logger.info(
            "Orden %s: %s %s %s @ %s (estado=%s)",
            getattr(order, "client_order_id", "?"),
            getattr(order, "order_side", "?"),
            getattr(order, "instrument_id", "?"),
            getattr(order, "quantity", "?"),
            getattr(order, "price", "MKT"),
            getattr(order, "status", "?"),
        )

    def _on_fill_event(self, fill: Any) -> None:
        """Callback cuando se ejecuta un fill de orden."""
        logger.info(
            "FILL: %s %s %s @ %s (comision=%s)",
            getattr(fill, "instrument_id", "?"),
            getattr(fill, "side", "?"),
            getattr(fill, "qty", "?"),
            getattr(fill, "px", "?"),
            getattr(fill, "commission", "?"),
        )

    def _on_position_event(self, position: Any) -> None:
        """Callback cuando cambia una posicion."""
        logger.info(
            "POSICION: %s %s qty=%s precio_medio=%s PnL=%s",
            getattr(position, "instrument_id", "?"),
            "long" if getattr(position, "is_net_long", False) else "short",
            getattr(position, "quantity", "?"),
            getattr(position, "average_price", "?"),
            getattr(position, "unrealized_pnl", "?"),
        )

    # ------------------------------------------------------------------
    # Signal handlers
    # ------------------------------------------------------------------

    def _install_signal_handlers(self) -> None:
        """Instala manejadores para SIGINT/SIGTERM para salida limpia."""

        def _handle_signal(signum, frame):
            logger.info("\nSeñal %d recibida. Deteniendo...", signum)
            self.stop()
            sys.exit(0)

        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)


def run_live_strategy(
    config: LiveConfig,
    lab_strategy: LabStrategy,
    symbols: list[str],
    bar_type_spec: str = "1-MINUTE-LAST-EXTERNAL",
) -> None:
    """Punto de entrada para ejecutar una estrategia en modo live/paper.

    Args:
        config: Configuracion live/paper (LiveConfig).
        lab_strategy: Instancia de estrategia del laboratorio (Strategy del laboratorio).
        symbols: Lista de símbolos a operar (ej. ["AAPL", "MSFT"]).
        bar_type_spec: Especificación de barra para suscripcion (ej. "1-MINUTE-LAST-EXTERNAL").
    """
    runner = LiveStrategyRunner(config, lab_strategy, symbols, bar_type_spec)
    runner.start()
