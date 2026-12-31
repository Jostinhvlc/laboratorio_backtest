"""Configuracion de ejecucion live/paper para IBKR y Sandbox."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class VenueCredentials(BaseModel):
    """Credenciales de acceso a un venue (IBKR, Sandbox, etc.)."""

    model_config = ConfigDict(extra="forbid")

    venue: str = Field(description="Nombre del venue (ej. 'IBKR', 'SANDBOX')")
    venue_type: Literal["ibkr", "sandbox"] = Field(description="Tipo de venue de NautilusTrader")
    account_id: str | None = Field(
        default=None,
        description="ID de cuenta del venue (para IBKR, el account_id de TWS/Gateway)",
    )
    api_key: str | None = Field(default=None, description="API key (si el venue lo requiere)")
    api_secret: str | None = Field(default=None, description="API secret (si el venue lo requiere)")
    host: str = Field(default="127.0.0.1", description="Host del gateway del venue")
    port: int | None = Field(default=None, description="Puerto del gateway del venue")
    client_id: int = Field(default=1, description="Client ID para la conexion al venue")
    trading_mode: Literal["paper", "live"] = Field(
        default="paper",
        description="Modo de trading: paper o live",
    )
    read_only_api: bool = Field(
        default=True,
        description="Si True, no se permite ejecucion de ordenes (solo lectura)",
    )


class LiveConfig(BaseModel):
    """Configuracion completa para ejecucion live/paper."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(default=False, description="Si el modo live/pair esta habilitado")
    mode: Literal["paper", "live"] = Field(default="paper", description="Modo de ejecucion")
    venue: str = Field(default="SANDBOX", description="Nombre del venue a usar")
    venue_type: Literal["ibkr", "sandbox"] = Field(default="sandbox", description="Tipo de venue")
    initial_capital: float = Field(default=100_000.0, description="Capital inicial en moneda base")
    base_currency: str = Field(default="USD", description="Moneda base de la cuenta")
    max_positions: int = Field(
        default=5, ge=1, description="Maximo numero de posiciones simultaneas"
    )
    max_gross_leverage: float = Field(default=1.0, gt=0, description="Apalancamiento bruto maximo")
    sizing_mode: str = Field(
        default="compounding",
        description="Modo de dimensionamiento: fixed_notional, compounding o full_equity",
    )
    risk_fraction_per_trade: float = Field(
        default=0.25,
        gt=0,
        le=5,
        description="Fraccion de capital por operacion",
    )
    max_daily_drawdown_pct: float = Field(
        default=0.05,
        ge=0,
        le=1,
        description="Drawdown diario maximo permitido (0.05 = 5%)",
    )
    max_order_notional: float | None = Field(
        default=None,
        gt=0,
        description="Notional maximo por orden individual",
    )
    cancel_all_on_disconnect: bool = Field(
        default=True,
        description="Cancelar todas las ordenes abiertas al desconectar",
    )
    reconcile_on_startup: bool = Field(
        default=True,
        description="Reconciliar posiciones al iniciar sesion",
    )
    credentials: VenueCredentials | None = Field(
        default=None,
        description="Credenciales del venue (si no se usan variables de entorno)",
    )
