"""Estrategia causal de ruptura Donchian (trend following) con gestion de riesgo ATR."""

from __future__ import annotations

import pandas as pd

from laboratorio.estrategias.base import Strategy
from laboratorio.estrategias.cruce_medias import _compute_atr
from laboratorio.schemas import Signal


class DonchianBreakoutStrategy(Strategy):
    """Rompe maximo/minimo de las ultimas N barras (excluyendo la barra actual para evitar fuga)."""

    def generate_signals(self, bars_by_symbol: dict[str, pd.DataFrame]) -> list[Signal]:
        entry_win = int(self.params.get("entry_window", 20))
        exit_win = int(self.params.get("exit_window", 10))
        atr_win = int(self.params.get("atr_window", 14))
        sl_mult = float(self.params.get("stop_loss_atr", 2.0))
        tp_mult = float(self.params.get("take_profit_atr", 0.0))

        if entry_win < 2 or exit_win < 2:
            raise ValueError("entry_window y exit_window deben ser >= 2.")

        signals: list[Signal] = []
        for symbol in sorted(bars_by_symbol):
            df = bars_by_symbol[symbol]
            min_len = max(entry_win, exit_win, atr_win) + 2
            if len(df) < min_len:
                continue

            high = df["high"]
            low = df["low"]
            close = df["close"]
            atr = _compute_atr(df, atr_win)

            # shift(1) para comparar el cierre de t contra el canal de [t-N, ..., t-1]
            upper_entry = high.shift(1).rolling(entry_win, min_periods=entry_win).max()
            lower_entry = low.shift(1).rolling(entry_win, min_periods=entry_win).min()
            upper_exit = high.shift(1).rolling(exit_win, min_periods=exit_win).max()
            lower_exit = low.shift(1).rolling(exit_win, min_periods=exit_win).min()

            pos_state = 0
            for i in range(len(df)):
                ts = df.index[i]
                u_in = upper_entry.iloc[i]
                l_in = lower_entry.iloc[i]
                u_out = upper_exit.iloc[i]
                l_out = lower_exit.iloc[i]
                atr_val = atr.iloc[i]
                if pd.isna(u_in) or pd.isna(l_out) or pd.isna(atr_val) or atr_val <= 0:
                    continue

                c = float(close.iloc[i])
                new_state = pos_state
                if pos_state == 0:
                    if c > float(u_in):
                        new_state = 1
                    elif self.allow_short and c < float(l_in):
                        new_state = -1
                elif pos_state == 1:
                    if c < float(l_out):
                        new_state = -1 if (self.allow_short and c < float(l_in)) else 0
                elif pos_state == -1:
                    if c > float(u_out):
                        new_state = 1 if c > float(u_in) else 0

                if new_state != pos_state:
                    sl: float | None = None
                    tp: float | None = None
                    if new_state == 1:
                        sl = c - sl_mult * float(atr_val) if sl_mult > 0 else None
                        tp = c + tp_mult * float(atr_val) if tp_mult > 0 else None
                        score = (c - float(u_in)) / float(atr_val)
                    elif new_state == -1:
                        sl = c + sl_mult * float(atr_val) if sl_mult > 0 else None
                        tp = c - tp_mult * float(atr_val) if tp_mult > 0 else None
                        score = (float(l_in) - c) / float(atr_val)
                    else:
                        score = 0.0

                    signals.append(
                        Signal(
                            timestamp=ts.to_pydatetime(),
                            symbol=symbol,
                            target_direction=new_state,  # type: ignore[arg-type]
                            priority_score=float(abs(score)),
                            stop_loss=sl,
                            take_profit=tp,
                            tag="donchian",
                        )
                    )
                    pos_state = new_state

        signals.sort(key=lambda s: (s.timestamp, -abs(s.priority_score), s.symbol))
        return signals
