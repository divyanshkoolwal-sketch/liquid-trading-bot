import time
from datetime import datetime, timezone
import config


class RiskManager:
    def __init__(self, starting_equity: float):
        self.starting_equity = starting_equity
        self.halted_until: float = 0.0
        self.daily_loss: float = 0.0
        self.day_start_equity: float = starting_equity
        self._position_open_times: dict[str, float] = {}  # symbol -> epoch seconds
        self._trailing_stops: dict[str, float] = {}       # symbol -> current SL price

    def check_can_trade(self, current_equity: float) -> bool:
        now = time.time()

        # Circuit breaker cooldown
        if now < self.halted_until:
            remaining = int(self.halted_until - now)
            print(f"[RISK] Circuit breaker active. {remaining}s remaining.")
            return False

        # Drawdown check
        drawdown = (self.starting_equity - current_equity) / self.starting_equity
        if drawdown >= config.MAX_DRAWDOWN_PCT:
            self.halted_until = now + config.CIRCUIT_BREAKER_COOLDOWN
            print(f"[RISK] CIRCUIT BREAKER: {drawdown*100:.1f}% drawdown. Halting {config.CIRCUIT_BREAKER_COOLDOWN//60} min.")
            return False

        # Daily loss check (reset at UTC midnight)
        self.daily_loss = self.day_start_equity - current_equity
        daily_loss_pct = self.daily_loss / self.day_start_equity
        if daily_loss_pct >= config.MAX_DAILY_LOSS_PCT:
            print(f"[RISK] Daily loss limit hit ({daily_loss_pct*100:.1f}%). No more trades today.")
            return False

        return True

    def register_position_open(self, symbol: str):
        self._position_open_times[symbol] = time.time()

    def position_age(self, symbol: str) -> float:
        """Returns position age in seconds."""
        open_time = self._position_open_times.get(symbol, time.time())
        return time.time() - open_time

    def is_position_expired(self, symbol: str) -> bool:
        return self.position_age(symbol) >= config.MAX_POSITION_DURATION

    def update_trailing_stop(self, position, current_price: float) -> float | None:
        """
        Updates trailing stop for a position.
        Returns new SL price if updated, None otherwise.
        """
        symbol = position.symbol
        entry = position.entry_price

        if position.side == "long":
            unrealized_pct = (current_price - entry) / entry
            if unrealized_pct >= config.TRAILING_STOP_ACTIVATION:
                new_stop = current_price * (1 - config.TRAILING_STOP_DISTANCE)
                current_stop = self._trailing_stops.get(symbol, 0.0)
                if new_stop > current_stop:
                    self._trailing_stops[symbol] = new_stop
                    return new_stop
        else:  # short
            unrealized_pct = (entry - current_price) / entry
            if unrealized_pct >= config.TRAILING_STOP_ACTIVATION:
                new_stop = current_price * (1 + config.TRAILING_STOP_DISTANCE)
                current_stop = self._trailing_stops.get(symbol, float("inf"))
                if new_stop < current_stop:
                    self._trailing_stops[symbol] = new_stop
                    return new_stop

        return None

    def clear_position(self, symbol: str):
        self._position_open_times.pop(symbol, None)
        self._trailing_stops.pop(symbol, None)

    def validate_sl_tp(self, direction: str, mark_price: float, sl: float, tp: float) -> bool:
        """Sanity check that SL/TP are on the correct side of entry."""
        if direction == "long":
            return sl < mark_price < tp
        else:
            return tp < mark_price < sl

    def reset_day(self, current_equity: float):
        self.day_start_equity = current_equity
        self.daily_loss = 0.0
