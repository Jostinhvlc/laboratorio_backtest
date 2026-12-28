"""Contratos y esquemas Pydantic del laboratorio de backtesting."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator


class MarketProfile(BaseModel):
    """Perfil de costos, calendario y anualizacion para un mercado."""

    model_config = ConfigDict(extra="forbid")

    name: str
    asset_class: str = "generic"
    base_currency: str = "USD"
    calendar: str = "generic"
    periods_per_year: int = Field(gt=0)
    frequency: str = "1d"
    price_type: Literal["last", "mid", "bid", "ask", "adjusted_close_ohlc"] = "last"
    includes_delisted: bool = False
    tick_size: float = Field(default=0.01, gt=0)
    step_size: float = Field(default=1.0, gt=0)
    commission_pct: float = Field(default=0.0005, ge=0)
    min_commission: float = Field(default=0.0, ge=0)
    slippage_bps: float = Field(default=2.0, ge=0)
    spread_bps: float = Field(default=0.0, ge=0)
    short_borrow_fee_annual: float = Field(default=0.0, ge=0)
    funding_rate_per_period: float = Field(default=0.0, ge=0)
    swap_long_annual: float = Field(default=0.0, ge=0)
    swap_short_annual: float = Field(default=0.0, ge=0)
    max_volume_participation: float = Field(default=0.0, ge=0, le=1.0)
    risk_free_rate_annual: float = 0.0

    def scaled_friction(self, factor: float) -> MarketProfile:
        """Devuelve una copia con comisiones, slippage, spread y carry escalados."""
        return self.model_copy(
            update={
                "commission_pct": self.commission_pct * factor,
                "min_commission": self.min_commission * factor,
                "slippage_bps": self.slippage_bps * factor,
                "spread_bps": self.spread_bps * factor,
                "short_borrow_fee_annual": self.short_borrow_fee_annual * factor,
                "funding_rate_per_period": self.funding_rate_per_period * factor,
                "swap_long_annual": self.swap_long_annual * factor,
                "swap_short_annual": self.swap_short_annual * factor,
            }
        )


class PassFailCriteria(BaseModel):
    """Umbrales pre-registrados antes de ver resultados."""

    min_trades: int = Field(default=30, ge=1)
    min_coin_toss_percentile: float = Field(default=95.0, ge=0, le=100)
    max_pbo: float = Field(default=0.30, ge=0, le=1.0)
    min_dsr: float = Field(default=0.95, ge=0, le=1.0)
    min_wf_oos_is_ratio: float = 0.50
    max_drawdown_limit: float = Field(default=0.35, gt=0, le=1.0)
    must_survive_2x_friction: bool = True


class ExperimentConfig(BaseModel):
    """Pre-registro completo de un experimento de investigacion."""

    experiment_name: str
    hypothesis: str
    strategy_name: str
    market_profile: str
    symbols: list[str] = Field(min_length=1)
    benchmark_symbol: str
    initial_capital: float = Field(default=100_000.0, gt=0)
    sizing_mode: Literal["fixed_notional", "compounding", "full_equity"] = "compounding"
    risk_fraction_per_trade: float = Field(default=0.25, gt=0, le=5.0)
    max_positions: int = Field(default=5, ge=1)
    max_gross_leverage: float = Field(default=1.0, gt=0)
    allow_short: bool = True
    holdout_fraction: float = Field(default=0.25, gt=0, lt=0.6)
    random_seed: int = 42
    coin_toss_simulations: int = Field(default=1000, ge=100)
    monte_carlo_simulations: int = Field(default=1000, ge=100)
    walk_forward_splits: int = Field(default=5, ge=2)
    purge_bars: int = Field(default=5, ge=0)
    embargo_bars: int = Field(default=5, ge=0)
    strategy_params: dict[str, Any] = Field(default_factory=dict)
    pass_fail_criteria: PassFailCriteria = Field(default_factory=PassFailCriteria)

    @field_validator("symbols")
    @classmethod
    def unique_symbols(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("symbols no puede contener duplicados")
        return value


class SourceMetadata(BaseModel):
    """Metadata persistida junto a cada serie procesada."""

    symbol: str
    source_file: str
    market: str
    frequency: str
    periods_per_year: int
    original_timezone: str
    price_type: str
    currency: str
    includes_delisted: bool
    splits_dividends_adjusted: bool
    row_count: int
    start_utc: str
    end_utc: str
    duplicates_removed: int
    missing_gaps_detected: int
    outliers_flagged: int
    sha256: str
    ingested_at_utc: str


class Signal(BaseModel):
    """Senal causal generada al cierre de `timestamp` para ejecutarse en la siguiente barra."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    timestamp: datetime
    symbol: str
    target_direction: Literal[-1, 0, 1]
    priority_score: float = 0.0
    stop_loss: float | None = None
    take_profit: float | None = None
    weight: float | None = None
    tag: str = ""


class Order(BaseModel):
    """Orden encolada desde t para ejecutarse en open[t+1+lag]."""

    created_at: datetime
    execute_after_bar_index: int
    symbol: str
    side: Literal["buy", "sell"]
    quantity: float = Field(gt=0)
    target_direction: Literal[-1, 0, 1]
    priority_score: float = 0.0
    stop_loss: float | None = None
    take_profit: float | None = None
    reason: str = "signal"


class Fill(BaseModel):
    """Ejecucion efectiva de una orden."""

    timestamp: datetime
    symbol: str
    side: Literal["buy", "sell"]
    quantity: float
    ref_price: float
    exec_price: float
    fx_rate: float
    commission: float
    slippage_cost: float
    spread_cost: float
    reason: str


class Trade(BaseModel):
    """Operacion cerrada (o liquidada al cierre mark-to-market del backtest)."""

    trade_id: int
    symbol: str
    direction: Literal["long", "short"]
    entry_time: datetime
    exit_time: datetime
    quantity: float
    entry_ref_price: float
    exit_ref_price: float
    entry_exec_price: float
    exit_exec_price: float
    fx_rate: float
    gross_pnl: float
    commission_cost: float
    slippage_cost: float
    spread_cost: float
    financing_cost: float
    net_pnl: float
    return_pct: float
    r_multiple: float | None = None
    bars_held: int
    exit_reason: str


class BacktestResult(BaseModel):
    """Salida completa de una corrida del motor multi-activo."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    initial_capital: float
    final_equity: float
    cash_end: float
    total_commission: float
    total_slippage: float
    total_spread: float
    total_financing: float
    closed_gross_pnl: float
    unrealized_pnl_ref: float
    liquidity_capped_orders: int
    equity_curve: pd.DataFrame
    trades: pd.DataFrame
    fills: pd.DataFrame
    positions_snapshot: list[dict[str, Any]]
    metadata: dict[str, Any] = Field(default_factory=dict)
