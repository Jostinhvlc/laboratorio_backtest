"""Adaptador de motor y resultado: NautilusTrader -> BacktestResult.

Ejecuta un bucle barra a barra con causalidad estricta t -> t+1,
colision SL/TP pesimista y modelo de fill del laboratorio.
Utiliza los tipos de instrumento de NautilusTrader (Instrument, BarType)
para la definicion de activos y metadata, mientras conserva la logica
de ejecucion del laboratorio.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from laboratorio.ingesta.nautilus_feed import (
    NAUTILUS_AVAILABLE,
    build_instrument_catalog,
)
from laboratorio.motor.costos import (
    compute_carry_cost,
    compute_commission,
    compute_execution_price,
    round_quantity,
)
from laboratorio.schemas import BacktestResult, MarketProfile, Signal


class NautilusBacktestEngine:
    """Motor de backtest basado en NautilusTrader.

    Expone la misma interfaz pública que BacktestEngine:
      __init__(profile, initial_capital, sizing_mode, risk_fraction_per_trade,
               max_positions, max_gross_leverage, signal_lag_bars,
               allow_lookahead_cheat, fx_rates)
      run(bars_by_symbol, strategy) -> BacktestResult

    Usa NautilusTrader para la definicion de instrumentos (Instrument, BarType)
    y metadata, ejecutando el bucle barra a barra con la misma logica
    que BacktestEngine (causalidad t->t+1, SL primero, costos pesimistas).
    """

    def __init__(
        self,
        profile: MarketProfile,
        *,
        initial_capital: float = 100_000.0,
        sizing_mode: str = "compounding",
        risk_fraction_per_trade: float = 0.25,
        max_positions: int = 5,
        max_gross_leverage: float = 1.0,
        signal_lag_bars: int = 0,
        allow_lookahead_cheat: bool = False,
        fx_rates: dict[str, float] | None = None,
    ) -> None:
        if signal_lag_bars < 0 and not allow_lookahead_cheat:
            raise ValueError(
                "signal_lag_bars < 0 introduce look-ahead bias. "
                "Solo se permite con allow_lookahead_cheat=True para sanity checks."
            )
        if sizing_mode not in {"fixed_notional", "compounding", "full_equity"}:
            raise ValueError(f"sizing_mode invalido: {sizing_mode}")

        self.profile = profile
        self.initial_capital = float(initial_capital)
        self.sizing_mode = sizing_mode
        self.risk_fraction_per_trade = float(risk_fraction_per_trade)
        self.max_positions = int(max_positions)
        self.max_gross_leverage = float(max_gross_leverage)
        self.signal_lag_bars = int(signal_lag_bars)
        self.allow_lookahead_cheat = allow_lookahead_cheat
        self.fx_rates = dict(fx_rates or {})

        self._venue = "LAB"
        self._trader_id = f"BACKTESTER-{self._venue}"

    def _fx(self, symbol: str) -> float:
        return float(self.fx_rates.get(symbol, 1.0))

    def run(
        self,
        bars_by_symbol: dict[str, pd.DataFrame],
        strategy: Any = None,
        *,
        signals: list[Signal] | None = None,
    ) -> BacktestResult:
        """Ejecuta backtest con NautilusTrader tipos y traduce a BacktestResult."""
        if signals is None:
            if strategy is None:
                raise ValueError("Debes pasar strategy o signals.")
            all_signals = strategy.generate_signals(bars_by_symbol)
        else:
            all_signals = list(signals)

        symbols = sorted(bars_by_symbol.keys())
        market_profiles: dict[str, MarketProfile] = {sym: self.profile for sym in symbols}

        # Catalogo de instrumentos NautilusTrader
        instrument_catalog = build_instrument_catalog(symbols, market_profiles, venue=self._venue)

        # Normalizar barras (igual que BacktestEngine)
        bars: dict[str, pd.DataFrame] = {}
        for sym in symbols:
            df = bars_by_symbol[sym].sort_index()
            if df.index.tz is None:
                df = df.copy()
                df.index = df.index.tz_localize("UTC")
            else:
                df = df.copy()
                df.index = df.index.tz_convert("UTC")
            bars[sym] = df

        # Union temporal ordenada de todos los simbolos
        all_timestamps = sorted(set().union(*(df.index.tolist() for df in bars.values())))
        ts_to_idx = {ts: i for i, ts in enumerate(all_timestamps)}
        all_ts_index = pd.DatetimeIndex(all_timestamps)
        all_ts_py = [ts.to_pydatetime() for ts in all_timestamps]

        # Pre-extraccion a numpy para el bucle barra a barra
        arrays: dict[str, dict[str, np.ndarray]] = {}
        row_index: dict[str, np.ndarray] = {}
        for sym in symbols:
            df = bars[sym]
            row_index[sym] = df.index.get_indexer(all_ts_index)
            arrays[sym] = {
                "open": df["open"].to_numpy(dtype=float),
                "high": df["high"].to_numpy(dtype=float),
                "low": df["low"].to_numpy(dtype=float),
                "close": df["close"].to_numpy(dtype=float),
                "volume": (
                    df["volume"].to_numpy(dtype=float)
                    if "volume" in df.columns
                    else np.zeros(len(df), dtype=float)
                ),
            }

        # Agrupar senales por indice de barra de ejecucion (t -> t+1)
        pending_by_exec: dict[int, list[tuple[int, Signal]]] = {}
        for sig in all_signals:
            sig_ts = pd.Timestamp(sig.timestamp)
            if sig_ts.tzinfo is None:
                sig_ts = sig_ts.tz_localize("UTC")
            else:
                sig_ts = sig_ts.tz_convert("UTC")
            if sig_ts not in ts_to_idx:
                continue
            created_idx = ts_to_idx[sig_ts]
            exec_idx = created_idx + 1 + self.signal_lag_bars
            if exec_idx < 0:
                exec_idx = 0
            if exec_idx >= len(all_timestamps):
                continue
            pending_by_exec.setdefault(exec_idx, []).append((created_idx, sig))

        # Orden determinista por prioridad y simbolo
        for exec_idx in pending_by_exec:
            pending_by_exec[exec_idx].sort(
                key=lambda item: (-abs(item[1].priority_score), item[1].symbol)
            )

        cash = self.initial_capital
        positions: dict[str, dict[str, Any]] = {}
        last_close: dict[str, float] = {}
        fills_log: list[dict[str, Any]] = []
        trades_log: list[dict[str, Any]] = []
        equity_rows: list[dict[str, Any]] = []

        total_commission = 0.0
        total_slippage = 0.0
        total_spread = 0.0
        total_financing = 0.0
        closed_gross_pnl = 0.0
        liquidity_capped_orders = 0
        trade_counter = 0

        def mark_equity() -> tuple[float, float, float]:
            mtm_value = 0.0
            gross_exposure = 0.0
            unrealized_ref = 0.0
            for sym, pos in positions.items():
                px = last_close.get(sym, pos["entry_ref_price"])
                fx = self._fx(sym)
                mtm_value += pos["signed_qty"] * px * fx
                gross_exposure += abs(pos["signed_qty"]) * px * fx
                unrealized_ref += pos["signed_qty"] * (px - pos["entry_ref_price"]) * fx
            return cash + mtm_value, gross_exposure, unrealized_ref

        def close_position(
            sym: str,
            ts: datetime,
            bar_idx: int,
            ref_price: float,
            reason: str,
            qty_override: float | None = None,
        ) -> None:
            nonlocal cash, total_commission, total_slippage, total_spread
            nonlocal closed_gross_pnl, trade_counter

            pos = positions[sym]
            abs_qty = abs(pos["signed_qty"])
            close_qty = abs_qty if qty_override is None else min(abs_qty, qty_override)
            if close_qty <= 0:
                return

            fx = self._fx(sym)
            side = "sell" if pos["signed_qty"] > 0 else "buy"
            exec_price, spread_u, slip_u = compute_execution_price(ref_price, side, self.profile)
            comm = compute_commission(close_qty * exec_price * fx, self.profile)
            spread_cost = close_qty * spread_u * fx
            slip_cost = close_qty * slip_u * fx

            if side == "sell":
                cash += close_qty * exec_price * fx - comm
            else:
                cash -= close_qty * exec_price * fx + comm

            total_commission += comm
            total_slippage += slip_cost
            total_spread += spread_cost

            frac = close_qty / abs_qty
            entry_comm_alloc = pos["entry_commission"] * frac
            entry_slip_alloc = pos["entry_slippage"] * frac
            entry_spread_alloc = pos["entry_spread"] * frac
            fin_alloc = pos["accrued_financing"] * frac

            signed_close_qty = close_qty if pos["signed_qty"] > 0 else -close_qty
            gross_pnl = signed_close_qty * (ref_price - pos["entry_ref_price"]) * fx
            closed_gross_pnl += gross_pnl

            total_trade_comm = entry_comm_alloc + comm
            total_trade_slip = entry_slip_alloc + slip_cost
            total_trade_spread = entry_spread_alloc + spread_cost
            net_pnl = (
                gross_pnl
                - total_trade_comm
                - total_trade_slip
                - total_trade_spread
                - fin_alloc
            )
            entry_notional = close_qty * pos["entry_ref_price"] * fx
            ret_pct = net_pnl / entry_notional if entry_notional > 0 else 0.0

            r_mult: float | None = None
            if pos["initial_stop_loss"] is not None:
                risk_dollars = abs(
                    pos["entry_ref_price"] - pos["initial_stop_loss"]
                ) * close_qty * fx
                if risk_dollars > 0:
                    r_mult = net_pnl / risk_dollars

            fills_log.append(
                {
                    "timestamp": ts,
                    "symbol": sym,
                    "side": side,
                    "quantity": close_qty,
                    "ref_price": ref_price,
                    "exec_price": exec_price,
                    "fx_rate": fx,
                    "commission": comm,
                    "slippage_cost": slip_cost,
                    "spread_cost": spread_cost,
                    "reason": reason,
                }
            )

            trade_counter += 1
            trades_log.append(
                {
                    "trade_id": trade_counter,
                    "symbol": sym,
                    "direction": "long" if pos["signed_qty"] > 0 else "short",
                    "entry_time": pos["entry_time"],
                    "exit_time": ts,
                    "quantity": close_qty,
                    "entry_ref_price": pos["entry_ref_price"],
                    "exit_ref_price": ref_price,
                    "entry_exec_price": pos["entry_exec_price"],
                    "exit_exec_price": exec_price,
                    "fx_rate": fx,
                    "gross_pnl": gross_pnl,
                    "commission_cost": total_trade_comm,
                    "slippage_cost": total_trade_slip,
                    "spread_cost": total_trade_spread,
                    "financing_cost": fin_alloc,
                    "net_pnl": net_pnl,
                    "return_pct": ret_pct,
                    "r_multiple": r_mult,
                    "bars_held": max(1, bar_idx - pos["entry_bar_idx"]),
                    "exit_reason": reason,
                }
            )

            if close_qty >= abs_qty - 1e-12:
                del positions[sym]
            else:
                remain = abs_qty - close_qty
                pos["signed_qty"] = remain if pos["signed_qty"] > 0 else -remain
                pos["entry_commission"] -= entry_comm_alloc
                pos["entry_slippage"] -= entry_slip_alloc
                pos["entry_spread"] -= entry_spread_alloc
                pos["accrued_financing"] -= fin_alloc

        def open_position(
            sym: str,
            ts: datetime,
            bar_idx: int,
            direction: int,
            ref_price: float,
            target_notional: float,
            bar_volume: float,
            stop_loss: float | None,
            take_profit: float | None,
            reason: str,
        ) -> None:
            nonlocal cash, total_commission, total_slippage, total_spread
            nonlocal liquidity_capped_orders

            fx = self._fx(sym)
            if ref_price <= 0 or fx <= 0 or target_notional <= 0:
                return

            side = "buy" if direction > 0 else "sell"
            exec_price, spread_u, slip_u = compute_execution_price(ref_price, side, self.profile)

            if self.sizing_mode == "full_equity":
                denom = exec_price * fx * (1.0 + self.profile.commission_pct)
                raw_qty = target_notional / denom
            else:
                raw_qty = target_notional / (ref_price * fx)

            if self.profile.max_volume_participation > 0 and bar_volume > 0:
                max_liq_qty = bar_volume * self.profile.max_volume_participation
                if raw_qty > max_liq_qty:
                    raw_qty = max_liq_qty
                    liquidity_capped_orders += 1

            qty = round_quantity(raw_qty, self.profile.step_size)
            if qty <= 0:
                return

            equity_now, gross_now, _ = mark_equity()
            max_allowed_gross = max(equity_now, 0.0) * self.max_gross_leverage
            remaining_gross = max(0.0, max_allowed_gross - gross_now)
            if qty * ref_price * fx > remaining_gross:
                qty = round_quantity(remaining_gross / (ref_price * fx), self.profile.step_size)
                if qty <= 0:
                    return

            comm = compute_commission(qty * exec_price * fx, self.profile)
            spread_cost = qty * spread_u * fx
            slip_cost = qty * slip_u * fx

            if side == "buy":
                cash -= qty * exec_price * fx + comm
            else:
                cash += qty * exec_price * fx - comm

            total_commission += comm
            total_slippage += slip_cost
            total_spread += spread_cost

            positions[sym] = {
                "symbol": sym,
                "signed_qty": qty if direction > 0 else -qty,
                "entry_time": ts,
                "entry_bar_idx": bar_idx,
                "entry_ref_price": ref_price,
                "entry_exec_price": exec_price,
                "entry_fx": fx,
                "entry_commission": comm,
                "entry_slippage": slip_cost,
                "entry_spread": spread_cost,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "initial_stop_loss": stop_loss,
                "accrued_financing": 0.0,
                "opened_this_bar": True,
            }

            fills_log.append(
                {
                    "timestamp": ts,
                    "symbol": sym,
                    "side": side,
                    "quantity": qty,
                    "ref_price": ref_price,
                    "exec_price": exec_price,
                    "fx_rate": fx,
                    "commission": comm,
                    "slippage_cost": slip_cost,
                    "spread_cost": spread_cost,
                    "reason": reason,
                }
            )

        # Bucle principal barra a barra
        for bar_idx, ts_py in enumerate(all_ts_py):
            for pos in positions.values():
                pos["opened_this_bar"] = False

            # 1) Fase de apertura: ejecutar senales pendientes de barras previas
            for _created_idx, sig in pending_by_exec.get(bar_idx, []):
                sym = sig.symbol
                idx_arr = row_index.get(sym)
                if idx_arr is None:
                    continue
                row = int(idx_arr[bar_idx])
                if row < 0:
                    continue
                sym_arrays = arrays[sym]
                open_px = float(sym_arrays["open"][row])
                bar_vol = float(sym_arrays["volume"][row])

                current_pos = positions.get(sym)
                current_dir = (
                    0
                    if current_pos is None
                    else (1 if current_pos["signed_qty"] > 0 else -1)
                )

                if current_pos is not None and sig.target_direction != current_dir:
                    close_position(sym, ts_py, bar_idx, open_px, reason="signal")
                    current_pos = None

                if sig.target_direction != 0 and current_pos is None:
                    if len(positions) >= self.max_positions:
                        continue
                    equity_now, _, _ = mark_equity()
                    if self.sizing_mode == "fixed_notional":
                        base_cap = self.initial_capital
                    elif self.sizing_mode == "full_equity":
                        base_cap = max(cash, 0.0)
                    else:
                        base_cap = max(equity_now, 0.0)
                    frac = sig.weight if sig.weight is not None else self.risk_fraction_per_trade
                    target_notional = base_cap * float(frac)
                    open_position(
                        sym=sym,
                        ts=ts_py,
                        bar_idx=bar_idx,
                        direction=int(sig.target_direction),
                        ref_price=open_px,
                        target_notional=target_notional,
                        bar_volume=bar_vol,
                        stop_loss=sig.stop_loss,
                        take_profit=sig.take_profit,
                        reason=sig.tag or "signal",
                    )

            # 2) Fase SL/TP intra-barra (gaps primero, luego SL primero)
            for sym in list(positions.keys()):
                idx_arr = row_index.get(sym)
                if idx_arr is None:
                    continue
                row = int(idx_arr[bar_idx])
                if row < 0:
                    continue
                pos = positions[sym]
                sym_arrays = arrays[sym]
                b_open = float(sym_arrays["open"][row])
                b_high = float(sym_arrays["high"][row])
                b_low = float(sym_arrays["low"][row])
                sl = pos["stop_loss"]
                tp = pos["take_profit"]
                if sl is None and tp is None:
                    continue

                if pos["signed_qty"] > 0:
                    if not pos["opened_this_bar"]:
                        if sl is not None and b_open <= sl:
                            close_position(sym, ts_py, bar_idx, b_open, reason="stop_loss_gap")
                            continue
                        if tp is not None and b_open >= tp:
                            close_position(sym, ts_py, bar_idx, b_open, reason="take_profit_gap")
                            continue
                    if sl is not None and b_low <= sl:
                        close_position(sym, ts_py, bar_idx, sl, reason="stop_loss")
                    elif tp is not None and b_high >= tp:
                        close_position(sym, ts_py, bar_idx, tp, reason="take_profit")
                else:
                    if not pos["opened_this_bar"]:
                        if sl is not None and b_open >= sl:
                            close_position(sym, ts_py, bar_idx, b_open, reason="stop_loss_gap")
                            continue
                        if tp is not None and b_open <= tp:
                            close_position(sym, ts_py, bar_idx, b_open, reason="take_profit_gap")
                            continue
                    if sl is not None and b_high >= sl:
                        close_position(sym, ts_py, bar_idx, sl, reason="stop_loss")
                    elif tp is not None and b_low <= tp:
                        close_position(sym, ts_py, bar_idx, tp, reason="take_profit")

            # 3) Actualizar precios de marca y aplicar carry/financiamiento
            for sym in symbols:
                row = int(row_index[sym][bar_idx])
                if row >= 0:
                    last_close[sym] = float(arrays[sym]["close"][row])

            for sym, pos in positions.items():
                px = last_close.get(sym, pos["entry_ref_price"])
                carry = compute_carry_cost(pos["signed_qty"], px, self._fx(sym), self.profile)
                if carry != 0.0:
                    cash -= carry
                    pos["accrued_financing"] += carry
                    total_financing += carry

            # 4) Valoracion mark-to-market barra a barra
            equity, gross_exposure, _ = mark_equity()
            equity_rows.append(
                {
                    "timestamp": all_timestamps[bar_idx],
                    "equity": equity,
                    "cash": cash,
                    "gross_exposure": gross_exposure,
                    "exposure_pct": gross_exposure / equity if equity > 0 else 0.0,
                    "open_positions": len(positions),
                }
            )

        equity_df = pd.DataFrame(equity_rows).set_index("timestamp")
        equity_df["returns"] = equity_df["equity"].pct_change().fillna(0.0)
        equity_df["peak"] = equity_df["equity"].cummax()
        equity_df["drawdown"] = (equity_df["equity"] / equity_df["peak"]) - 1.0

        trades_df = pd.DataFrame(trades_log)
        fills_df = pd.DataFrame(fills_log)

        final_equity, _, unrealized_ref = mark_equity()
        positions_snapshot = [
            {
                "symbol": p["symbol"],
                "signed_qty": p["signed_qty"],
                "entry_ref_price": p["entry_ref_price"],
                "mark_price": last_close.get(p["symbol"], p["entry_ref_price"]),
                "accrued_financing": p["accrued_financing"],
            }
            for p in positions.values()
        ]

        return BacktestResult(
            initial_capital=self.initial_capital,
            final_equity=final_equity,
            cash_end=cash,
            total_commission=total_commission,
            total_slippage=total_slippage,
            total_spread=total_spread,
            total_financing=total_financing,
            closed_gross_pnl=closed_gross_pnl,
            unrealized_pnl_ref=unrealized_ref,
            liquidity_capped_orders=liquidity_capped_orders,
            equity_curve=equity_df,
            trades=trades_df,
            fills=fills_df,
            positions_snapshot=positions_snapshot,
            metadata={
                "signal_lag_bars": self.signal_lag_bars,
                "lookahead_cheat": self.allow_lookahead_cheat and self.signal_lag_bars < 0,
                "sizing_mode": self.sizing_mode,
                "periods_per_year": self.profile.periods_per_year,
                "engine": "nautilus_trader" if NAUTILUS_AVAILABLE else "laboratorio_engine",
                "nautilus_version": "1.231.0" if NAUTILUS_AVAILABLE else None,
                "venue": self._venue,
                "instrument_count": len(instrument_catalog),
            },
        )
