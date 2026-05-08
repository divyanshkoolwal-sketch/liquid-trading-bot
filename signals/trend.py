import pandas as pd
import numpy as np
from signals import Signal
from utils import calc_ema, calc_adx, calc_atr
import config


class TrendSignal:
    def __init__(self):
        self.adx_value: float = 0.0
        self._prev_fast_above: bool | None = None

    def calculate(self, df: pd.DataFrame) -> Signal:
        if len(df) < config.EMA_SLOW + 5:
            return Signal(score=0.0, direction="flat", strength=0.0)

        close = df["close"]
        ema_fast = calc_ema(close, config.EMA_FAST)
        ema_slow = calc_ema(close, config.EMA_SLOW)
        self.adx_value = calc_adx(df, config.ADX_PERIOD)

        # Current state
        fast_above = ema_fast.iloc[-1] > ema_slow.iloc[-1]
        fast_above_prev = ema_fast.iloc[-2] > ema_slow.iloc[-2]

        # ADX filter — only trade with confirmed trend
        if self.adx_value < config.ADX_THRESHOLD:
            return Signal(score=0.0, direction="flat", strength=0.0)

        # EMA separation normalized by ATR
        atr = calc_atr(df)
        ema_sep = abs(ema_fast.iloc[-1] - ema_slow.iloc[-1])
        sep_normalized = min(ema_sep / atr, 2.0) / 2.0 if atr > 0 else 0.0

        # ADX strength: scale from threshold to 50
        adx_strength = min((self.adx_value - config.ADX_THRESHOLD) / 30.0, 1.0)

        strength = (sep_normalized + adx_strength) / 2.0

        if fast_above:
            return Signal(score=strength, direction="long", strength=strength)
        else:
            return Signal(score=-strength, direction="short", strength=strength)
