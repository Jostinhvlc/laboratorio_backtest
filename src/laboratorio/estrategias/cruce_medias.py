"""Estrategia de referencia: cruce causal de medias moviles con SL/TP por ATR."""

from __future__ import annotations

import numpy as np
import pandas as pd

from laboratorio.estrategias.base import Strategy
from laboratorio.schemas import Signal


def _compute_atr(df: pd.DataFrame, window: int) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.rolling(window=window, min_periods=window).mean()


class CruceMediasStrategy(Strategy):
    """Cruce SMA rapida vs lenta (100% causal) con ATR para SL/TP opcional."""

    def generate_signals(self, bars_by_symbol: dict[str, pd.DataFrame]) -> list[Signal]:
        fast = int(self.params.get("fast_window", 15))
        slow = int(self.params.get("slow_window", 45))
        atr_win = int(self.params.get("atr_window", 14))
        sl_mult = float(self.params.get("stop_loss_atr", 0.0))
        tp_mult = float(self.params.get("take_profit_atr", 0.0))

        if fast >= slow:
            raise ValueError("fast_window debe ser estrictamente menor que slow_window.")

        signals: list[Signal] = []
        for symbol in sorted(bars_by_symbol):
            df = bars_by_symbol[symbol]
            if len(df) < slow + 1:
                continue

            close = df["close"]
            sma_fast = close.rolling(window=fast, min_periods=fast).mean()
            sma_slow = close.rolling(window=slow, min_periods=slow).mean()
            atr = _compute_atr(df, atr_win)

            diff = (sma_fast - sma_slow) / sma_slow.replace(0.0, np.nan)
            regime = pd.Series(0, index=df.index, dtype=int)
            regime[sma_fast > sma_slow] = 1
            if self.allow_short:
                regime[sma_fast < sma_slow] = -1
            else:
                regime[sma_fast < sma_slow] = 0

            valid = sma_slow.notna() & atr.notna()
            prev_regime = regime.shift(1).fillna(0).astype(int)
            transitions = valid & (regime != prev_regime)

            for ts in df.index[transitions]:
                direction = int(regime.loc[ts])
                price = float(close.loc[ts])
                atr_val = float(atr.loc[ts])
                score = float(abs(diff.loc[ts])) if pd.notna(diff.loc[ts]) else 0.0

                stop_loss: float | None = None
                take_profit: float | None = None
                if direction == 1:
                    if sl_mult > 0:
                        stop_loss = price - sl_mult * atr_val
                    if tp_mult > 0:
                        take_profit = price + tp_mult * atr_val
                elif direction == -1:
                    if sl_mult > 0:
                        stop_loss = price + sl_mult * atr_val
                    if tp_mult > 0:
                        take_profit = price - tp_mult * atr_val

                signals.append(
                    Signal(
                        timestamp=ts.to_pydatetime(),
                        symbol=symbol,
                        target_direction=direction,  # type: ignore[arg-type]
                        priority_score=score,
                        stop_loss=stop_loss,
                        take_profit=take_profit,
                        tag="sma_cross",
                    )
                )

        signals.sort(key=lambda s: (s.timestamp, -abs(s.priority_score), s.symbol))
        return signals
