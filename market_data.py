import pandas as pd
from liquidtrading.errors import LiquidError
from utils import candles_to_df, calc_atr, retry
import config


class MarketDataFetcher:
    """All API calls go through executor._call() to serialize nonce generation."""

    def __init__(self, executor):
        self.executor = executor
        self.client = executor.client
        self.candles_5m: pd.DataFrame = pd.DataFrame()
        self.candles_1m: pd.DataFrame = pd.DataFrame()

    def _get_candles(self, symbol, interval, limit):
        return self.executor._call(self.client.get_candles, symbol, interval=interval, limit=limit)

    @retry(max_attempts=3, base_delay=1.0)
    def load_history(self, symbol: str, interval: str, count: int = 200):
        candles = self._get_candles(symbol, interval, count)
        df = candles_to_df(candles)
        if interval == "5m":
            self.candles_5m = df
        elif interval == "1m":
            self.candles_1m = df

    def update_candles(self, symbol: str, interval: str):
        """Fetch latest candles and merge. Silently skips on API error — cached data is used instead."""
        try:
            candles = self._get_candles(symbol, interval, 10)
        except LiquidError:
            # Transient API failure — keep using cached candles, no crash
            return

        df_new = candles_to_df(candles)
        if df_new.empty:
            return

        if interval == "5m":
            if self.candles_5m.empty:
                self.candles_5m = df_new
            else:
                combined = pd.concat([self.candles_5m, df_new], ignore_index=True)
                combined = combined.drop_duplicates(subset="timestamp").sort_values("timestamp").reset_index(drop=True)
                self.candles_5m = combined.tail(300).reset_index(drop=True)
        elif interval == "1m":
            if self.candles_1m.empty:
                self.candles_1m = df_new
            else:
                combined = pd.concat([self.candles_1m, df_new], ignore_index=True)
                combined = combined.drop_duplicates(subset="timestamp").sort_values("timestamp").reset_index(drop=True)
                self.candles_1m = combined.tail(300).reset_index(drop=True)

    @retry(max_attempts=3, base_delay=1.0)
    def get_ticker(self, symbol: str):
        return self.executor._call(self.client.get_ticker, symbol)

    def current_atr(self, period: int = 14) -> float:
        return calc_atr(self.candles_5m, period)
