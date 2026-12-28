"""Modelo de ejecucion, redondeo y costos por tipo de mercado."""

from __future__ import annotations

import math

from laboratorio.schemas import MarketProfile


def round_quantity(qty: float, step_size: float) -> float:
    """Redondea hacia abajo al multiplo valido de step_size."""
    if qty <= 0:
        return 0.0
    steps = math.floor((qty + 1e-12) / step_size)
    return round(steps * step_size, 10)


def compute_execution_price(
    ref_price: float,
    side: str,
    profile: MarketProfile,
) -> tuple[float, float, float]:
    """Calcula precio ejecutado pesimista y costos unitarios de spread y slippage.

    Retorna: (exec_price, spread_per_unit, slippage_per_unit)
    donde siempre se cumple:
      - buy:  exec_price - ref_price == spread_per_unit + slippage_per_unit
      - sell: ref_price - exec_price == spread_per_unit + slippage_per_unit
    """
    half_spread = ref_price * (profile.spread_bps / 2.0) / 10_000.0
    base_slip = ref_price * profile.slippage_bps / 10_000.0
    tick = profile.tick_size

    if side == "buy":
        raw_exec = ref_price + half_spread + base_slip
        exec_price = math.ceil((raw_exec - 1e-12) / tick) * tick
        total_impact = exec_price - ref_price
    elif side == "sell":
        raw_exec = ref_price - half_spread - base_slip
        raw_exec = max(raw_exec, tick)
        exec_price = math.floor((raw_exec + 1e-12) / tick) * tick
        total_impact = ref_price - exec_price
    else:
        raise ValueError(f"Lado invalido: {side}")

    # Para conservar exactitud contable, la fraccion de redondeo de tick se imputa a slippage.
    slip_per_unit = total_impact - half_spread
    return exec_price, half_spread, slip_per_unit


def compute_commission(notional: float, profile: MarketProfile) -> float:
    """Comision con minimo por orden."""
    if notional <= 0:
        return 0.0
    return max(profile.min_commission, notional * profile.commission_pct)


def compute_carry_cost(
    signed_qty: float,
    mark_price: float,
    fx_rate: float,
    profile: MarketProfile,
) -> float:
    """Costo de financiamiento por barra (borrow fee, funding o swap). Positivo = costo."""
    notional = abs(signed_qty) * mark_price * fx_rate
    if notional <= 0:
        return 0.0
    cost = 0.0
    ppy = float(profile.periods_per_year)
    if signed_qty < 0 and profile.short_borrow_fee_annual > 0:
        cost += notional * (profile.short_borrow_fee_annual / ppy)
    if profile.funding_rate_per_period != 0.0:
        # Convencion perpetuos: longs pagan funding positivo, shorts lo reciben
        sign = 1.0 if signed_qty > 0 else -1.0
        cost += sign * notional * profile.funding_rate_per_period
    if signed_qty > 0 and profile.swap_long_annual != 0.0:
        cost += notional * (profile.swap_long_annual / ppy)
    if signed_qty < 0 and profile.swap_short_annual != 0.0:
        cost += notional * (profile.swap_short_annual / ppy)
    return cost
