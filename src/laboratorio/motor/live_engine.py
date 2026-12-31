"""Motor de ejecucion live/paper basado en NautilusTrader TradingNode.

Proporciona una interfaz unificada para conectar a venues de ejecucion
(IBKR, Sandbox) en modo paper o live, con gestion de ordens, posiciones,
cuenta y reconciliacion.
"""

from __future__ import annotations

import asyncio
import logging
from decimal import Decimal
from typing import Any

from nautilus_trader.adapters.sandbox.config import SandboxExecutionClientConfig
from nautilus_trader.config import TradingNodeConfig
from nautilus_trader.live.node import TradingNode
from nautilus_trader.model.identifiers import InstrumentId, TraderId
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.trading.strategy import Strategy

from laboratorio.config.live_config import LiveConfig

logger = logging.getLogger(__name__)


class NautilusLiveEngine:
    """Motor de ejecucion live/paper basado en NautilusTrader TradingNode.

    Envuelve a TradingNode y proporciona una interfaz simplificada para:
      - Conectar/desconectar a venues (IBKR, Sandbox)
      - Enviar/cancelar/modificar ordenes
      - Consultar posiciones, cuenta y ordenes abiertas
      - Reconciliar estado al conectar
    """

    def __init__(self, config: LiveConfig) -> None:
        self.config = config
        self._node: TradingNode | None = None
        self._trader_id = TraderId(f"LAB-{config.venue}-001")
        self._loop: asyncio.AbstractEventLoop | None = None
        self._is_connected = False
        self._instrument_map: dict[str, Instrument] = {}
        self._symbols: list[str] = []
        self._order_callbacks: list[Any] = []
        self._fill_callbacks: list[Any] = []
        self._position_callbacks: list[Any] = []

    @property
    def is_connected(self) -> bool:
        """Retorna True si el nodo esta conectado y funcionando."""
        return self._is_connected and self._node is not None and self._node.is_running()

    @property
    def trader_id(self) -> TraderId:
        """Retorna el TraderId del nodo."""
        return self._trader_id

    def _build_node_config(self, symbols: list[str]) -> TradingNodeConfig:
        """Construye la configuracion de TradingNode segun el venue configurado."""
        venue = self.config.venue
        venue_type = self.config.venue_type
        mode = self.config.mode

        instrument_ids = [InstrumentId(f"{sym}.{venue}") for sym in symbols]

        if venue_type == "ibkr":
            # Configurar IBKR
            from nautilus_trader.adapters.interactive_brokers.config import (
                InteractiveBrokersDataClientConfig,
                InteractiveBrokersExecClientConfig,
            )

            ib_port = self.config.credentials.port if self.config.credentials else None
            if ib_port is None:
                ib_port = 7497 if mode == "paper" else 7496

            data_client_config = InteractiveBrokersDataClientConfig(
                instrument_provider=self._build_ibkr_instrument_provider(instrument_ids),
                ibg_host=self.config.credentials.host if self.config.credentials else "127.0.0.1",
                ibg_port=ib_port,
                ibg_client_id=self.config.credentials.client_id if self.config.credentials else 1,
                trading_mode=mode,  # type: ignore[arg-type]
            )

            exec_client_config = InteractiveBrokersExecClientConfig(
                instrument_provider=self._build_ibkr_instrument_provider(instrument_ids),
                ibg_host=self.config.credentials.host if self.config.credentials else "127.0.0.1",
                ibg_port=ib_port,
                ibg_client_id=self.config.credentials.client_id if self.config.credentials else 1,
                account_id=self.config.credentials.account_id or "",
                trading_mode=mode,  # type: ignore[arg-type]
            )

            return TradingNodeConfig(
                trader_id=self._trader_id,
                data_clients={"IBKR": data_client_config},
                exec_clients={"IBKR": exec_client_config},
            )

        # Sandbox (venue simulado de NautilusTrader)
        starting_balances = [
            f"{self.config.initial_capital:.2f} {self.config.base_currency}"
        ]

        exec_client_config = SandboxExecutionClientConfig(
            venue=venue,
            starting_balances=starting_balances,
            base_currency=self.config.base_currency,
            oms_type="NETTING",
            account_type="MARGIN",
            default_leverage=Decimal(str(self.config.max_gross_leverage)),
        )

        return TradingNodeConfig(
            trader_id=self._trader_id,
            exec_clients={venue: exec_client_config},
        )

    def _build_ibkr_instrument_provider(
        self, instrument_ids: list[InstrumentId]
    ) -> Any:
        """Construye la configuracion del proveedor de instrumentos de IBKR."""
        from nautilus_trader.adapters.interactive_brokers.config import (
            InteractiveBrokersInstrumentProviderConfig,
            SymbologyMethod,
        )

        return InteractiveBrokersInstrumentProviderConfig(
            load_ids=frozenset(instrument_ids),
            symbology_method=SymbologyMethod.IB_SIMPLIFIED,
        )

    def connect(self, symbols: list[str]) -> None:
        """Conecta al venue configurado y suscribe a los instrumentos dados."""
        if self._is_connected:
            logger.warning("Ya hay una conexion activa al venue %s", self.config.venue)
            return

        self._symbols = list(symbols)
        node_config = self._build_node_config(symbols)

        self._node = TradingNode(config=node_config)
        self._loop = self._node.get_event_loop()

        # Registrar callbacks de mensaje bus para ordenes, fills y posiciones
        self._node.add_stream_processor(self._on_bus_message)

        # Construir y arrancar el nodo
        self._node.build()
        self._node.run()

        self._is_connected = True
        logger.info(
            "Conectado al venue %s (modo=%s, trader_id=%s)",
            self.config.venue,
            self.config.mode,
            self._trader_id,
        )

        # Solicitar instrumentos y reconciliar si esta configurado
        for symbol in symbols:
            iid = InstrumentId(f"{symbol}.{self.config.venue}")
            self._node.trader.request_instrument(iid)
            self._instrument_map[symbol] = self._node.cache.instrument(iid)

        if self.config.reconcile_on_startup:
            self.reconcile_positions()

    def disconnect(self) -> None:
        """Desconecta del venue, cancelando ordenes abiertas si está configurado."""
        if not self._is_connected or self._node is None:
            return

        if self.config.cancel_all_on_disconnect:
            self.cancel_all_orders()

        self._node.stop()
        self._node.dispose()
        self._is_connected = False
        self._node = None
        self._loop = None
        logger.info("Desconectado del venue %s", self.config.venue)

    def _on_bus_message(self, msg: Any) -> None:
        """Procesa mensajes del bus interno de Nautilus (ordenes, fills, posiciones)."""
        from nautilus_trader.model.events import Order, OrderFill

        if isinstance(msg, Order):
            for cb in self._order_callbacks:
                try:
                    cb(msg)
                except Exception:
                    logger.exception("Error en callback de orden")

        elif isinstance(msg, OrderFill):
            for cb in self._fill_callbacks:
                try:
                    cb(msg)
                except Exception:
                    logger.exception("Error en callback de fill")

    # ------------------------------------------------------------------
    # API de ordenes
    # ------------------------------------------------------------------

    def submit_order(self, order_request: Any) -> Any:
        """Envía una orden al venue y retorna el objeto Order de Nautilus."""
        if not self.is_connected:
            raise RuntimeError("No hay conexión activa al venue")
        return self._node.trader.submit_order(order_request)

    def cancel_order(self, order_id: Any) -> Any:
        """Cancela una orden por su ID."""
        if not self.is_connected:
            raise RuntimeError("No hay conexión activa al venue")
        return self._node.trader.cancel_order(order_id)

    def cancel_all_orders(self) -> None:
        """Cancela todas las ordenes abiertas."""
        if not self.is_connected:
            return
        self._node.trader.cancel_all_orders()

    def modify_order(self, order_id: Any, **kwargs: Any) -> Any:
        """Modifica una orden existente."""
        if not self.is_connected:
            raise RuntimeError("No hay conexión activa al venue")
        return self._node.trader.modify_order(order_id, **kwargs)

    # ------------------------------------------------------------------
    # Consultas de estado
    # ------------------------------------------------------------------

    def get_positions(self) -> list[Any]:
        """Retorna todas las posiciones abiertas."""
        if not self.is_connected:
            return []
        return list(self._node.portfolio.open_positions)

    def get_position(self, symbol: str) -> Any | None:
        """Retorna la posición para un símbolo específico."""
        if not self.is_connected:
            return None
        iid = InstrumentId(f"{symbol}.{self.config.venue}")
        return self._node.cache.position(iid)

    def get_account(self) -> Any:
        """Retorna la información de la cuenta."""
        if not self.is_connected:
            raise RuntimeError("No hay conexión activa al venue")
        return self._node.portfolio.account

    def get_open_orders(self) -> list[Any]:
        """Retorna todas las órdenes abiertas."""
        if not self.is_connected:
            return []
        return list(self._node.cache.orders)

    def get_order(self, order_id: Any) -> Any | None:
        """Retorna una orden por su ID."""
        if not self.is_connected:
            return None
        return self._node.cache.order(order_id)

    def get_instrument(self, symbol: str) -> Instrument | None:
        """Retorna el Instrument de Nautilus para un símbolo."""
        if symbol in self._instrument_map:
            return self._instrument_map[symbol]
        if not self.is_connected:
            return None
        iid = InstrumentId(f"{symbol}.{self.config.venue}")
        instrument = self._node.cache.instrument(iid)
        if instrument:
            self._instrument_map[symbol] = instrument
        return instrument

    # ------------------------------------------------------------------
    # Reconciliación y callbacks
    # ------------------------------------------------------------------

    def reconcile_positions(self) -> None:
        """Reconciliar posiciones con el venue al iniciar sesión."""
        if not self.is_connected:
            return
        self._node.trader.reconcile()

    def on_order(self, callback: Any) -> None:
        """Registra un callback para eventos de orden."""
        self._order_callbacks.append(callback)

    def on_fill(self, callback: Any) -> None:
        """Registra un callback para eventos de llenado de orden."""
        self._fill_callbacks.append(callback)

    def on_position(self, callback: Any) -> None:
        """Registra un callback para eventos de cambio de posición."""
        self._position_callbacks.append(callback)

    # ------------------------------------------------------------------
    # Estrategias
    # ------------------------------------------------------------------

    def add_strategy(self, strategy: Strategy) -> None:
        """Añade una estrategia al nodo de ejecución."""
        if not self.is_connected:
            raise RuntimeError("No hay conexión activa al venue")
        self._node.trader.add_strategy(strategy)

    def remove_strategy(self, strategy_id: str) -> None:
        """Elimina una estrategia del nodo."""
        if not self.is_connected:
            return
        self._node.trader.remove_strategy(strategy_id)
