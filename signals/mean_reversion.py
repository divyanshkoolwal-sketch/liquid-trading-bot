import pandas as pd
import numpy as np
from signals import Signal
from utils import calc_rsi
import config


class MeanReversionSignal:
    def calculate(self, df: pd.DataFrame) -> Signal:
        if len(df) < config.BB_PERIOD + config.RSI_PERIOD:
            return Signal(score=0.0, direction="flat", strength=0.0)

        close = df["close"]

        # Bollinger Bands
        sma = close.rolling(config.BB_PERIOD).mean()
        std = close.rolling(config.BB_PERIOD).std()
        upper = sma + (std * config.BB_STD)
        lower = sma - (std * config.BB_STD)

        current_price = close.iloc[-1]
        current_upper = upper.iloc[-1]
        current_lower = lower.iloc[-1]
        current_sma = sma.iloc[-1]
        current_std = std.iloc[-1]

        # RSI
        rsi = calc_rsi(close, config.RSI_PERIOD)
        current_rsi = rsi.iloc[-1]

        # Buy: price at/below lower band AND RSI oversold
        if current_price <= current_lower and current_rsi < config.RSI_OVERSOLD:
            # Strength: how far below band + how extreme RSI
            bb_distance = (current_lower - current_price) / (current_std + 1e-9)
            bb_strength = min(bb_distance / 1.0, 1.0)
            rsi_strength = (config.RSI_OVERSOLD - current_rsi) / config.RSI_OVERSOLD
            strength = (bb_strength + rsi_strength) / 2.0
            return Signal(score=strength, direction="long", strength=strength)

        # Sell: price at/above upper band AND RSI overbought
        if current_price >= current_upper and current_rsi > config.RSI_OVERBOUGHT:
            bb_distance = (current_price - current_upper) / (current_std + 1e-9)
            bb_strength = min(bb_distance / 1.0, 1.0)
            rsi_strength = (current_rsi - config.RSI_OVERBOUGHT) / (100 - config.RSI_OVERBOUGHT)
            strength = (bb_strength + rsi_strength) / 2.0
            return Signal(score=-strength, direction="short", strength=strength)

        # Price near midline — no signal (or slight mean-reversion pressure)
        # Give a weak nudge toward midline
        if current_price > current_sma:
            weak = min((current_price - current_sma) / (current_upper - current_sma + 1e-9), 0.3)
            return Signal(score=-weak * 0.3, direction="flat", strength=0.0)
        else:
            weak = min((current_sma - current_price) / (current_sma - current_lower + 1e-9), 0.3)
            return Signal(score=weak * 0.3, direction="flat", strength=0.0)
