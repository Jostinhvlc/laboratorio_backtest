"""Estrategia causal de reversion a la media usando RSI con salida por banda media."""

from __future__ import annotations

import numpy as np
import pandas as pd

from laboratorio.estrategias.base import Strategy
from laboratorio.estrategias.cruce_medias import _compute_atr
from laboratorio.schemas import Signal


def _compute_rsi(close: pd.Series, window: int) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / window, min_periods=window, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / window, min_periods=window, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0).where(avg_loss.notna() & avg_gain.notna())


class ReversionRSIStrategy(Strategy):
    """Compra en sobreventa (RSI < oversold), vende en sobrecompra (RSI > overbought)."""

    def generate_signals(self, bars_by_symbol: dict[str, pd.DataFrame]) -> list[Signal]:
        rsi_win = int(self.params.get("rsi_window", 14))
        oversold = float(self.params.get("oversold", 30.0))
        overbought = float(self.params.get("overbought", 70.0))
        exit_mid = float(self.params.get("exit_level", 50.0))
        atr_win = int(self.params.get("atr_window", 14))
        sl_mult = float(self.params.get("stop_loss_atr", 2.5))
        tp_mult = float(self.params.get("take_profit_atr", 3.0))

        if oversold >= exit_mid or exit_mid >= overbought:
            raise ValueError("Debe cumplirse oversold < exit_level < overbought.")

        signals: list[Signal] = []
        for symbol in sorted(bars_by_symbol):
            df = bars_by_symbol[symbol]
            if len(df) < max(rsi_win, atr_win) + 2:
                continue

            close = df["close"]
            rsi = _compute_rsi(close, rsi_win)
            atr = _compute_atr(df, atr_win)

            pos_state = 0
            for i in range(len(df)):
                ts = df.index[i]
                r_val = rsi.iloc[i]
                a_val = atr.iloc[i]
                if pd.isna(r_val) or pd.isna(a_val) or a_val <= 0:
                    continue
                rv = float(r_val)
                c = float(close.iloc[i])
                new_state = pos_state

                if pos_state == 0:
                    if rv <= oversold:
                        new_state = 1
                    elif self.allow_short and rv >= overbought:
                        new_state = -1
                elif pos_state == 1 and rv >= exit_mid:
                    new_state = 0
                elif pos_state == -1 and rv <= exit_mid:
                    new_state = 0

                if new_state != pos_state:
                    sl: float | None = None
                    tp: float | None = None
                    if new_state == 1:
                        sl = c - sl_mult * float(a_val) if sl_mult > 0 else None
                        tp = c + tp_mult * float(a_val) if tp_mult > 0 else None
                        score = abs(oversold - rv)
                    elif new_state == -1:
                        sl = c + sl_mult * float(a_val) if sl_mult > 0 else None
                        tp = c - tp_mult * float(a_val) if tp_mult > 0 else None
                        score = abs(rv - overbought)
                    else:
                        score = 0.0

                    signals.append(
                        Signal(
                            timestamp=ts.to_pydatetime(),
                            symbol=symbol,
                            target_direction=new_state,  # type: ignore[arg-type]
                            priority_score=float(score),
                            stop_loss=sl,
                            take_profit=tp,
                            tag="rsi_reversion",
                        )
                    )
                    pos_state = new_state

        signals.sort(key=lambda s: (s.timestamp, -abs(s.priority_score), s.symbol))
        return signals
