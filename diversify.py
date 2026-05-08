"""
Diversification bot — ETH, SOL, XRP, AVAX, DOGE
Rules:
  1. One position per symbol, opened on strong signal
  2. NEVER manually close — TP/SL on exchange handles exits
  3. 10-minute cooldown per symbol after any exit
  4. Only update trailing stop (no fee)
"""
import asyncio
import time
from datetime import datetime, timezone

from liquidtrading.errors import LiquidError, InsufficientBalanceError, OrderRejectedError

from market_data import MarketDataFetcher
from signals.trend import TrendSignal
from signals.mean_reversion import MeanReversionSignal
from signals.funding import FundingSignal
from ensemble import EnsembleCombiner
from executor import Executor
from risk_manager import RiskManager
from logger import TradeLogger
from utils import calc_atr
import config

SYMBOLS = [
    ("ETH-PERP",  15),
    ("SOL-PERP",  15),
    ("XRP-PERP",  15),
    ("AVAX-PERP", 10),
    ("DOGE-PERP", 10),
]
MIN_CONF       = 0.25
SL_MULT        = 1.2
TP_MULT        = 2.5
COOLDOWN       = 600   # 10 min per symbol after exit
TICK           = 6     # slightly slower than BTC bot to reduce API pressure


def make_state(executor):
    return {
        "data": MarketDataFetcher(executor),
        "trend": TrendSignal(),
        "mr": MeanReversionSignal(),
        "funding": FundingSignal(),
        "ensemble": EnsembleCombiner(),
        "in_pos": False,
        "last_exit": 0.0,
    }


async def main():
    print("=" * 60)
    print("  DIVERSIFY BOT  [ETH/SOL/XRP/AVAX/DOGE]")
    print(f"  Strong signals only (conf>={MIN_CONF}) | 10min cooldown/symbol")
    print("=" * 60)

    executor = Executor()
    risk = RiskManager(starting_equity=config.STARTING_EQUITY)
    logger = TradeLogger(db_path="trades_diversify.db")
    loop = asyncio.get_event_loop()

    states = {sym: make_state(executor) for sym, _ in SYMBOLS}
    lev_map = {sym: lev for sym, lev in SYMBOLS}

    print("Loading candle history...")
    for sym in states:
        await loop.run_in_executor(None, states[sym]["data"].load_history, sym, "5m", 200)
        await loop.run_in_executor(None, states[sym]["data"].load_history, sym, "1m", 100)
    print("  All symbols loaded.\n")

    while True:
        try:
            tick_start = time.time()

            account = await loop.run_in_executor(None, executor.get_account)
            positions = await loop.run_in_executor(None, executor.get_positions)
            equity = account.equity
            pos_map = {p.symbol: p for p in positions}

            # Per-symbol
            for sym, lev in SYMBOLS:
                st = states[sym]

                await loop.run_in_executor(None, st["data"].update_candles, sym, "5m")
                await loop.run_in_executor(None, st["data"].update_candles, sym, "1m")

                try:
                    ticker = await loop.run_in_executor(None, st["data"].get_ticker, sym)
                    mark_price = ticker.mark_price
                except Exception:
                    continue

                trend_s = st["trend"].calculate(st["data"].candles_5m)
                mr_s = st["mr"].calculate(st["data"].candles_1m)
                fund_s = st["funding"].calculate(ticker.funding_rate)
                direction, confidence = st["ensemble"].get_signal(
                    trend_s, mr_s, fund_s, st["trend"].adx_value
                )
                atr = calc_atr(st["data"].candles_5m)
                pos = pos_map.get(sym)

                # Detect exit by exchange
                if st["in_pos"] and pos is None:
                    st["last_exit"] = time.time()
                    st["in_pos"] = False
                    print(f"[DIV] {sym} closed by exchange. Cooling down {COOLDOWN//60}min.")
                    risk.clear_position(sym)
                    logger.log_trade("TP_SL_FILL", sym, "unknown", 0.0, equity_after=equity)

                st["in_pos"] = pos is not None

                # If in position: trailing stop only
                if pos:
                    new_sl = risk.update_trailing_stop(pos, mark_price)
                    if new_sl is not None:
                        await loop.run_in_executor(None, executor.update_tp_sl, sym, None, new_sl)
                        print(f"[DIV] {sym} trailing stop → {new_sl:.5f}")
                    continue

                # Cooldown check
                cooldown_remaining = COOLDOWN - (time.time() - st["last_exit"])
                if cooldown_remaining > 0:
                    continue

                # Open on strong signal
                if confidence < MIN_CONF or direction == "flat" or atr <= 0:
                    continue

                if not risk.check_can_trade(equity):
                    continue

                # Size: split available balance evenly across free slots
                free_slots = sum(1 for s, _ in SYMBOLS if not states[s]["in_pos"])
                usable = account.available_balance * 0.75
                size = round(max(5.0, usable / max(free_slots, 1)), 2)

                side = "buy" if direction == "long" else "sell"
                if direction == "long":
                    sl_price = round(mark_price - atr * SL_MULT, 5)
                    tp_price = round(mark_price + atr * TP_MULT, 5)
                else:
                    sl_price = round(mark_price + atr * SL_MULT, 5)
                    tp_price = round(mark_price - atr * TP_MULT, 5)

                if direction == "long" and not (sl_price < mark_price < tp_price):
                    continue
                if direction == "short" and not (tp_price < mark_price < sl_price):
                    continue

                notional = round(size * lev)
                print(f"\n[DIV] {sym} {direction.upper()} | "
                      f"${size}×{lev}x = ${notional} notional | "
                      f"conf={confidence:.2f} | TP={tp_price:.5f} SL={sl_price:.5f}\n")

                try:
                    order = await loop.run_in_executor(
                        None,
                        lambda s=sym, sd=side, sz=size, l=lev, sl=sl_price, tp=tp_price:
                            executor._call(executor.client.place_order,
                                           symbol=s, side=sd, type="market",
                                           size=sz, leverage=l, tp=tp, sl=sl)
                    )
                    if order:
                        st["in_pos"] = True
                        risk.register_position_open(sym)
                        logger.log_trade("OPEN", sym, side, size,
                                         entry_price=mark_price, equity_after=equity,
                                         signals={"trend": trend_s.score, "mr": mr_s.score})
                except (InsufficientBalanceError, OrderRejectedError) as e:
                    print(f"[DIV] {sym} rejected: {e}")
                except LiquidError as e:
                    print(f"[DIV] {sym} API error: {e}")

            # Dashboard
            ts = datetime.utcnow().strftime("%H:%M:%S")
            pct = (equity - config.STARTING_EQUITY) / config.STARTING_EQUITY * 100
            open_strs = []
            for p in positions:
                if p.symbol in dict(SYMBOLS):
                    notional = round(p.size * p.entry_price)
                    open_strs.append(f"{p.symbol} {p.side.upper()} ${notional} PnL={p.unrealized_pnl:+.2f}")
            pos_str = "  |  ".join(open_strs) if open_strs else "FLAT"
            print(f"[DIV {ts}] EQ=${equity:.2f} ({pct:+.1f}%) | {pos_str}")

            elapsed = time.time() - tick_start
            await asyncio.sleep(max(0, TICK - elapsed))

        except KeyboardInterrupt:
            print("\n[DIV] Shutting down.")
            break
        except Exception as e:
            print(f"[DIV] ERROR: {type(e).__name__}: {e}")
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
