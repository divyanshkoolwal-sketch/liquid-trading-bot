import time
import threading
from liquidtrading import LiquidClient
from liquidtrading.errors import (
    InsufficientBalanceError, OrderRejectedError, NotFoundError, LiquidError
)
import config
from utils import retry

# Minimum milliseconds between any two API calls to avoid replayed-nonce errors
_MIN_CALL_INTERVAL = 0.20  # 200ms — prevents rate-limit errors on rapid sequential calls


class Executor:
    def __init__(self):
        if not config.LIQUID_API_KEY or not config.LIQUID_API_SECRET:
            raise ValueError("LIQUID_API_KEY and LIQUID_API_SECRET must be set in .env")

        self.client = LiquidClient(
            api_key=config.LIQUID_API_KEY,
            api_secret=config.LIQUID_API_SECRET,
            max_retries=0,  # We handle retries ourselves to avoid nonce replay
        )
        self._lock = threading.Lock()
        self._last_call_time: float = 0.0

    def _call(self, fn, *args, **kwargs):
        """Serialize all SDK calls with a minimum interval to prevent nonce collisions."""
        with self._lock:
            now = time.time()
            gap = now - self._last_call_time
            if gap < _MIN_CALL_INTERVAL:
                time.sleep(_MIN_CALL_INTERVAL - gap)
            self._last_call_time = time.time()
            return fn(*args, **kwargs)

    @retry(max_attempts=3, base_delay=1.0)
    def get_account(self):
        return self._call(self.client.get_account)

    @retry(max_attempts=3, base_delay=1.0)
    def get_positions(self):
        return self._call(self.client.get_positions)

    def open_position(self, symbol: str, side: str, size: float,
                      leverage: int, tp: float | None = None,
                      sl: float | None = None):
        """
        Place a market order. On InsufficientBalance, retry with 50% size.
        Returns Order or None.
        """
        for attempt in range(2):
            try:
                order = self._call(
                    self.client.place_order,
                    symbol=symbol,
                    side=side,
                    type="market",
                    size=size,
                    leverage=min(leverage, config.MAX_LEVERAGE),
                    tp=tp,
                    sl=sl,
                )
                tp_str = f"{tp:.2f}" if tp else "none"
                sl_str = f"{sl:.2f}" if sl else "none"
                print(f"[EXEC] Opened {side.upper()} {symbol} ${size:.2f} @ {leverage}x | TP={tp_str} SL={sl_str}")
                return order

            except InsufficientBalanceError:
                if attempt == 0:
                    size = round(size * 0.5, 2)
                    print(f"[EXEC] Insufficient balance, retrying with ${size:.2f}")
                    if size < config.MIN_POSITION_USD:
                        print(f"[EXEC] Size ${size:.2f} below minimum, skipping.")
                        return None
                else:
                    print("[EXEC] Still insufficient balance after size reduction. Skipping.")
                    return None

            except OrderRejectedError as e:
                print(f"[EXEC] Order rejected: {e}")
                return None

            except LiquidError as e:
                print(f"[EXEC] API error placing order: {e}")
                return None

    def close_position(self, symbol: str):
        """Market close entire position."""
        try:
            result = self._call(self.client.close_position, symbol)
            print(f"[EXEC] Closed position {symbol}: {result.status}")
            return result
        except NotFoundError:
            print(f"[EXEC] No position found for {symbol} to close.")
            return None
        except LiquidError as e:
            # Last resort: reduce_only market order
            print(f"[EXEC] close_position failed ({e}), trying reduce_only order.")
            try:
                self._call(
                    self.client.place_order,
                    symbol=symbol,
                    side="sell",
                    type="market",
                    size=9999.0,
                    leverage=1,
                    reduce_only=True,
                )
            except Exception as e2:
                print(f"[EXEC] Reduce-only fallback also failed: {e2}")
            return None

    def update_tp_sl(self, symbol: str, tp: float | None = None, sl: float | None = None):
        """Update TP/SL on an existing position."""
        try:
            result = self._call(self.client.set_tp_sl, symbol=symbol, tp=tp, sl=sl)
            return result
        except (NotFoundError, LiquidError) as e:
            print(f"[EXEC] set_tp_sl failed for {symbol}: {e}")
            return None

    def cancel_open_orders(self):
        try:
            n = self._call(self.client.cancel_all_orders)
            if n > 0:
                print(f"[EXEC] Cancelled {n} open orders.")
        except LiquidError as e:
            print(f"[EXEC] cancel_all_orders failed: {e}")

    def get_open_orders(self):
        try:
            return self._call(self.client.get_open_orders)
        except LiquidError:
            return []
