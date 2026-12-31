"""Adaptador de estrategias: laboratorio Signal -> NautilusTrader OrderRequest."""

from __future__ import annotations

from datetime import UTC, datetime
from importlib import import_module
from typing import Any

import pandas as pd
from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.enums import OrderSide, TimeInForce
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy

from laboratorio.estrategias.base import Strategy as LabStrategy
from laboratorio.schemas import Signal


class NautilusStrategyConfig(StrategyConfig):
    """Configuracion para NautilusStrategyAdapter.

    Toda la informacion necesaria para reconstruir la estrategia del laboratorio
    y ejecutarla dentro del motor de NautilusTrader.
    """

    instrument_ids: list[str] = []
    bar_types: list[str] = []
    initial_capital: float = 100_000.0
    sizing_mode: str = "compounding"
    risk_fraction_per_trade: float = 0.25
    max_positions: int = 5
    max_gross_leverage: float = 1.0
    allow_short: bool = True
    fx_rates: dict[str, float] = None  # type: ignore[assignment]

    # Estrategia del laboratorio (serializada para importacion)
    lab_strategy_module: str = "laboratorio.estrategias.cruce_medias"
    lab_strategy_class: str = "CruceMediasStrategy"
    lab_strategy_params: dict[str, Any] = None  # type: ignore[assignment]

    strategy_id: str = "LAB-STRAT-001"
    order_id_tag: str = "LAB"


class NautilusStrategyAdapter(Strategy):
    """Wrapper que traduce Signal del laboratorio a OrderRequest de Nautilus.

    Regla causal: la senal generada al cierre de barra t se ejecuta en open[t+1].
    Nautilus backtester llena ordenes de mercado en la siguiente barra por defecto.
    """

    def __init__(self, config: NautilusStrategyConfig) -> None:
        super().__init__(config)
        self._config = config
        self._instrument_ids = config.instrument_ids
        self._bar_types = config.bar_types
        self._symbol_map = {
            sym: InstrumentId.from_str(iid) for sym, iid in zip(
                [iid.split(".")[0] for iid in config.instrument_ids],
                config.instrument_ids,
                strict=False,
            )
        }
        self._initial_capital = float(config.initial_capital)
        self._sizing_mode = config.sizing_mode
        self._risk_fraction = float(config.risk_fraction_per_trade)
        self._max_positions = int(config.max_positions)
        self._max_gross_leverage = float(config.max_gross_leverage)
        self._allow_short = bool(config.allow_short)
        self._fx_rates = dict(config.fx_rates or {})

        # Estrategia del laboratorio (se reconstruye en on_init)
        self._lab_strategy: LabStrategy | None = None

        # Buffer de barras acumuladas por simbolo (para generate_signals)
        self._bars_buffer: dict[str, list[dict[str, float]]] = {}
        self._timestamps_buffer: dict[str, list[datetime]] = {}

    def on_init(self) -> None:
        """Reconstruir la estrategia del laboratorio y suscribirse a instrumentos."""
        # Reconstruir estrategia del laboratorio
        mod = import_module(self._config.lab_strategy_module)
        cls = getattr(mod, self._config.lab_strategy_class)
        params = dict(self._config.lab_strategy_params or {})
        self._lab_strategy = cls(params=params, allow_short=self._config.allow_short)

        # Solicitar instrumentos (se reciben via on_instrument)
        for iid_str in self._instrument_ids:
            self.request_instrument(InstrumentId.from_str(iid_str))

    def on_instrument(self, instrument) -> None:
        """Cuando un instrumento esta disponible, suscribirse a sus barras."""
        symbol = str(instrument.id).split(".")[0]
        bar_type_str = self._bar_types_for_symbol(symbol)
        if bar_type_str:
            from nautilus_trader.model.data import BarType

            bar_type = BarType.from_str(bar_type_str)
            self.subscribe_bars(bar_type)

    def _bar_types_for_symbol(self, symbol: str) -> str | None:
        """Obtener el BarType str para un simbolo dado."""
        for bt in self._bar_types:
            if symbol in bt:
                return bt
        return None

    def on_bar(self, bar) -> None:
        """Procesar barra entrante: generar senales y emitir ordenes de Nautilus."""

        symbol = str(bar.bar_type.instrument_id).split(".")[0]

        # Acumular barra en el buffer
        ts = self._nanos_to_datetime(bar.ts_event)
        if symbol not in self._bars_buffer:
            self._bars_buffer[symbol] = []
            self._timestamps_buffer[symbol] = []

        self._bars_buffer[symbol].append(
            {
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "volume": float(bar.volume),
            }
        )
        self._timestamps_buffer[symbol].append(ts)

        # Construir DataFrames con historial acumulado hasta la barra actual
        bars_by_symbol: dict[str, pd.DataFrame] = {}
        for sym in self._bars_buffer:
            df = pd.DataFrame(self._bars_buffer[sym])
            df.index = pd.DatetimeIndex(self._timestamps_buffer[sym])
            bars_by_symbol[sym] = df

        # Generar senales con la estrategia del laboratorio
        if self._lab_strategy is None:
            return
        try:
            signals: list[Signal] = self._lab_strategy.generate_signals(bars_by_symbol)
        except Exception as e:
            self.log.error(f"Error generando senales: {e}")
            return

        # Ejecutar cada senal para este simbolo
        for signal in signals:
            if signal.symbol != symbol:
                continue
            self._execute_signal(signal, bars_by_symbol.get(symbol))

    def _execute_signal(self, signal: Signal, current_bar_df: pd.DataFrame | None) -> None:
        """Traducir una Signal a orden(es) de Nautilus y enviarlas."""
        sym = signal.symbol
        instrument_id = self._symbol_map.get(sym)
        if instrument_id is None:
            self.log.error(f"No instrument_id for symbol {sym}")
            return

        # Obtener precio de referencia (close de la barra actual)
        ref_price = self._get_ref_price(sym)
        if ref_price is None or ref_price <= 0:
            return

        fx = float(self._fx_rates.get(sym, 1.0))
        current_dir = self._position_direction(sym)

        # Si hay posicion y la senal pide cerrar o cambiar direccion, cerrar primero
        if current_dir != 0 and signal.target_direction != current_dir:
            self._close_position(sym)
            current_dir = 0

        # Ejecutar direccion objetivo
        if signal.target_direction == 0:
            if current_dir != 0:
                self._close_position(sym)
            return

        if signal.target_direction != 0 and current_dir != 0:
            return  # Misma direccion, no hacer nada

        # Abrir nueva posicion
        if len(self.portfolio.open_positions) >= self._max_positions:
            return

        # Calcular qty
        equity = (
            float(self.portfolio.total_balance)
            if self.portfolio is not None
            else self._initial_capital
        )
        if self._sizing_mode == "fixed_notional":
            base_cap = self._initial_capital
        elif self._sizing_mode == "full_equity":
            base_cap = (
                max(float(self.portfolio.cash), 0.0)
                if self.portfolio is not None and hasattr(self.portfolio, "cash")
                else self._initial_capital
            )
        else:
            base_cap = max(equity, 0.0)

        frac = signal.weight if signal.weight is not None else self._risk_fraction
        target_notional = base_cap * float(frac)

        qty_raw = target_notional / (ref_price * fx)
        instrument = self.cache.instrument(instrument_id)
        if instrument is None:
            return
        qty = instrument.make_qty(qty_raw)
        if qty.as_f64_c() <= 0:
            return

        # Verificar apalancamiento bruto
        gross_now = self._gross_exposure()
        max_allowed = max(equity, 0.0) * self._max_gross_leverage
        if qty.as_f64_c() * ref_price * fx > max(0.0, max_allowed - gross_now):
            remaining = max(0.0, max_allowed - gross_now) / (ref_price * fx)
            qty = instrument.make_qty(remaining)
            if qty.as_f64_c() <= 0:
                return

        side = OrderSide.BUY if signal.target_direction > 0 else OrderSide.SELL

        # Enviar orden de mercado de entrada
        order = self.order_factory.market(
            instrument_id=instrument_id,
            order_side=side,
            quantity=qty,
            time_in_force=TimeInForce.GTC,
        )
        self.submit_order(order)

        # Colocar SL y TP como ordenes contingentes
        if signal.stop_loss is not None:
            sl_price = instrument.make_price(float(signal.stop_loss))
            sl_order = self.order_factory.stop_market(
                instrument_id=instrument_id,
                order_side=OrderSide.SELL if side == OrderSide.BUY else OrderSide.BUY,
                quantity=qty,
                trigger_price=sl_price,
                time_in_force=TimeInForce.GTC,
            )
            self.submit_order(sl_order)

        if signal.take_profit is not None:
            tp_price = instrument.make_price(float(signal.take_profit))
            tp_order = self.order_factory.limit(
                instrument_id=instrument_id,
                order_side=OrderSide.SELL if side == OrderSide.BUY else OrderSide.BUY,
                quantity=qty,
                price=tp_price,
                time_in_force=TimeInForce.GTC,
            )
            self.submit_order(tp_order)

    def _get_ref_price(self, symbol: str) -> float | None:
        """Obtener el ultimo precio de referencia para un simbolo."""
        instrument = self.cache.instrument(self._symbol_map[symbol])
        if instrument is None:
            return None
        last_price = self.cache.last_price(instrument.id)
        if last_price is not None:
            return float(last_price)
        if symbol in self._bars_buffer and self._bars_buffer[symbol]:
            return self._bars_buffer[symbol][-1]["close"]
        return None

    def _position_direction(self, symbol: str) -> int:
        """Retornar 1 si long, -1 si short, 0 si flat."""
        instrument_id = self._symbol_map.get(symbol)
        if instrument_id is None:
            return 0
        pos = self.cache.position(instrument_id)
        if pos is None:
            return 0
        if pos.is_net_long:
            return 1
        if pos.is_net_short:
            return -1
        return 0

    def _close_position(self, symbol: str) -> None:
        """Cerrar toda la posicion de un simbolo."""
        instrument_id = self._symbol_map.get(symbol)
        if instrument_id is None:
            return
        self.close_all_positions(instrument_id=instrument_id, reduce_only=True)

    def _gross_exposure(self) -> float:
        """Calcular exposición bruta actual."""
        total = 0.0
        if self.portfolio is not None:
            for pos in self.portfolio.open_positions:
                total += abs(pos.quantity) * float(pos.average_price)
        return total

    @staticmethod
    def _nanos_to_datetime(ts_nanos: int) -> datetime:
        return datetime.fromtimestamp(ts_nanos / 1_000_000_000, tz=UTC)
