"""Wrapper del RiskEngine de NautilusTrader para controles de riesgo pre-trade.

Proporciona validaciones previas al envío de órdenes en modo live/paper:
- Apalancamiento bruto máximo
- Número máximo de posiciones
- Drawdown diario máximo
- Notional máximo por orden
- Kill switch automático
"""

from __future__ import annotations

from decimal import Decimal

from nautilus_trader.config import RiskEngineConfig
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.risk.engine import RiskEngine


class RiskEngineWrapper:
    """Wrapper alrededor del RiskEngine de NautilusTrader.

    Añade controles de riesgo específicos del laboratorio:
    - max_gross_leverage: apalancamiento bruto permitido
    - max_positions: número máximo de posiciones simultáneas
    - max_daily_drawdown_pct: drawdown diario máximo (0.05 = 5%)
    - max_order_notional: notional máximo por orden individual
    - kill_switch: detiene el trading si se superan los límites
    """

    def __init__(
        self,
        max_gross_leverage: float = 1.0,
        max_positions: int = 5,
        max_daily_drawdown_pct: float = 0.05,
        max_order_notional: float | None = None,
        kill_switch_enabled: bool = True,
    ) -> None:
        self.max_gross_leverage = max_gross_leverage
        self.max_positions = max_positions
        self.max_daily_drawdown_pct = max_daily_drawdown_pct
        self.max_order_notional = max_order_notional
        self.kill_switch_enabled = kill_switch_enabled

        self._risk_engine = RiskEngine(
            config=RiskEngineConfig(
                bypass=False,
                max_order_submit_rate="100/00:00:01",
                max_order_modify_rate="100/00:00:01",
                max_notional_per_order={},
                debug=False,
            )
        )

        self._daily_start_equity: float | None = None
        self._kill_switch_triggered = False
        self._kill_switch_reason: str | None = None
        self._max_notional_config: dict[InstrumentId, Decimal] = {}

        if max_order_notional is not None:
            # Se configurará por instrumento cuando se conozcan los IDs
            self._default_max_notional = Decimal(str(max_order_notional))
        else:
            self._default_max_notional = None

    @property
    def is_bypassed(self) -> bool:
        """Retorna True si el risk engine está en modo bypass."""
        return self._risk_engine.config.bypass

    @property
    def kill_switch_triggered(self) -> bool:
        """Retorna True si el kill switch se ha activado."""
        return self._kill_switch_triggered

    @property
    def kill_switch_reason(self) -> str | None:
        """Retorna la razón por la que se activó el kill switch."""
        return self._kill_switch_reason

    def set_max_notional_per_order(self, instrument_id: InstrumentId, notional: float) -> None:
        """Establece el notional máximo para un instrumento específico."""
        self._risk_engine.set_max_notional_per_order(
            instrument_id, Decimal(str(notional))
        )
        self._max_notional_config[instrument_id] = Decimal(str(notional))

    def set_daily_start_equity(self, equity: float) -> None:
        """Establece el equity de inicio de día para calcular drawdown."""
        self._daily_start_equity = equity

    def check_daily_drawdown(self, current_equity: float) -> str | None:
        """Verifica si el drawdown diario supera el límite.

        Retorna una razón de rechazo si se supera el límite, None en caso contrario.
        """
        if self._daily_start_equity is None or self._daily_start_equity <= 0:
            return None

        drawdown = (self._daily_start_equity - current_equity) / self._daily_start_equity
        if drawdown > self.max_daily_drawdown_pct:
            reason = (
                f"Daily drawdown {drawdown:.2%} exceeds limit "
                f"{self.max_daily_drawdown_pct:.2%}"
            )
            if self.kill_switch_enabled:
                self._kill_switch_triggered = True
                self._kill_switch_reason = reason
            return reason
        return None

    def check_max_positions(self, open_positions_count: int) -> str | None:
        """Verifica si se ha excedido el número máximo de posiciones."""
        if open_positions_count >= self.max_positions:
            reason = (
                f"Max positions {self.max_positions} reached "
                f"({open_positions_count} open)"
            )
            if self.kill_switch_enabled:
                self._kill_switch_triggered = True
                self._kill_switch_reason = reason
            return reason
        return None

    def check_max_leverage(
        self,
        current_gross_exposure: float,
        current_equity: float,
    ) -> str | None:
        """Verifica si el apalancamiento bruto supera el límite."""
        if current_equity <= 0:
            return None

        leverage = current_gross_exposure / current_equity
        if leverage > self.max_gross_leverage:
            reason = (
                f"Gross leverage {leverage:.2f}x exceeds limit "
                f"{self.max_gross_leverage:.2f}x"
            )
            if self.kill_switch_enabled:
                self._kill_switch_triggered = True
                self._kill_switch_reason = reason
            return reason
        return None

    def check_order_notional(
        self,
        instrument_id: InstrumentId,
        notional: float,
    ) -> str | None:
        """Verifica si el notional de una orden supera el límite."""
        limit = self._max_notional_config.get(
            instrument_id, self._default_max_notional
        )
        if limit is not None and notional > float(limit):
            reason = (
                f"Order notional {notional:.2f} exceeds max "
                f"{float(limit):.2f} for {instrument_id}"
            )
            if self.kill_switch_enabled:
                self._kill_switch_triggered = True
                self._kill_switch_reason = reason
            return reason
        return None

    def reset_kill_switch(self) -> None:
        """Reseta el kill switch (solo para uso administrativo)."""
        self._kill_switch_triggered = False
        self._kill_switch_reason = None

    def pre_trade_check(
        self,
        instrument_id: InstrumentId,
        order_notional: float,
        open_positions_count: int,
        current_gross_exposure: float,
        current_equity: float,
        daily_start_equity: float | None = None,
    ) -> tuple[bool, str | None]:
        """Ejecuta todos los controles pre-trade.

        Retorna (aprobado, razón_rechazo). Si aprobado es False, la orden
        no debe enviarse.
        """
        if self._kill_switch_triggered:
            return False, f"Kill switch activado: {self._kill_switch_reason}"

        if daily_start_equity is not None:
            self.set_daily_start_equity(daily_start_equity)

        # 1) Drawdown diario
        reason = self.check_daily_drawdown(current_equity)
        if reason:
            return False, reason

        # 2) Máximo posiciones
        reason = self.check_max_positions(open_positions_count)
        if reason:
            return False, reason

        # 3) Apalancamiento bruto
        reason = self.check_max_leverage(current_gross_exposure, current_equity)
        if reason:
            return False, reason

        # 4) Notional por orden
        reason = self.check_order_notional(instrument_id, order_notional)
        if reason:
            return False, reason

        return True, None
