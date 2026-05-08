"""
BTC-PERP bot — set-and-forget.
Rules:
  1. Open on strong signal (conf >= MIN_ENTRY_CONFIDENCE)
  2. NEVER manually close — TP/SL on exchange handles exits
  3. COOLDOWN_MINUTES after any exit before re-entering
  4. Only update trailing stop (free, no fee)
"""
import asyncio
import time
from datetime import datetime, timezone

import config
from market_data import MarketDataFetcher
from signals.trend import TrendSignal
from signals.mean_reversion import MeanReversionSignal
from signals.funding import FundingSignal
from ensemble import EnsembleCombiner
from position_sizer import calculate_position_size
from risk_manager import RiskManager
from executor import Executor
from logger import TradeLogger

SYM = config.PRIMARY_SYMBOL
COOLDOWN_SECONDS = 600   # 10 minutes between trades on same symbol


async def main():
    est_notional = int(config.STARTING_EQUITY * config.MAX_POSITION_PCT * config.LEVERAGE)
    print("=" * 60)
    print(f"  BTC BOT  [SET-AND-FORGET]")
    print(f"  {SYM} | {config.LEVERAGE}x | {int(config.MAX_POSITION_PCT*100)}% margin")
    print(f"  ~${est_notional} notional | 1% move = ~${est_notional//100}")
    print(f"  Entry: conf>={config.MIN_ENTRY_CONFIDENCE} | Cooldown: {COOLDOWN_SECONDS//60}min after exit")
    print("=" * 60)

    executor = Executor()
    data = MarketDataFetcher(executor)
    trend = TrendSignal()
    mr = MeanReversionSignal()
    funding_sig = FundingSignal()
    ensemble = EnsembleCombiner()
    risk = RiskManager(starting_equity=config.STARTING_EQUITY)
    logger = TradeLogger()
    loop = asyncio.get_event_loop()

    print("Loading candle history...")
    await loop.run_in_executor(None, data.load_history, SYM, "1m", config.CANDLE_HISTORY_COUNT)
    await loop.run_in_executor(None, data.load_history, SYM, "5m", 100)
    print(f"  {len(data.candles_1m)}×1m  {len(data.candles_5m)}×5m loaded\n")

    in_position = False
    last_exit_time = 0.0   # epoch — cooldown starts here

    while True:
        try:
            tick_start = time.time()

            ticker = await loop.run_in_executor(None, data.get_ticker, SYM)
            account = await loop.run_in_executor(None, executor.get_account)
            positions = await loop.run_in_executor(None, executor.get_positions)

            mark_price = ticker.mark_price
            equity = account.equity

            await loop.run_in_executor(None, data.update_candles, SYM, "1m")
            await loop.run_in_executor(None, data.update_candles, SYM, "5m")

            pos = next((p for p in positions if p.symbol == SYM), None)

            # Detect TP/SL fill (was in position, now gone)
            if in_position and pos is None:
                last_exit_time = time.time()
                in_position = False
                print(f"[BTC] Position closed by exchange. "
                      f"EQ=${equity:.2f}. Cooling down {COOLDOWN_SECONDS//60}min.")
                risk.clear_position(SYM)
                logger.log_trade("TP_SL_FILL", SYM, "unknown", 0.0, equity_after=equity)

            in_position = pos is not None

            # Signals
            trend_s = trend.calculate(data.candles_1m)
            mr_s = mr.calculate(data.candles_1m)
            fund_s = funding_sig.calculate(ticker.funding_rate)
            direction, confidence = ensemble.get_signal(
                trend_s, mr_s, fund_s, trend.adx_value
            )
            atr = data.current_atr()

            # If in position: only update trailing stop
            if pos:
                new_sl = risk.update_trailing_stop(pos, mark_price)
                if new_sl is not None:
                    await loop.run_in_executor(None, executor.update_tp_sl, SYM, None, new_sl)
                    print(f"[BTC] Trailing stop locked at {new_sl:.2f}")

            # If flat: check cooldown, then enter on strong signal
            elif not in_position:
                cooldown_remaining = COOLDOWN_SECONDS - (time.time() - last_exit_time)
                can_trade = risk.check_can_trade(equity)

                if cooldown_remaining > 0:
                    pass  # silent — dashboard shows cooldown
                elif can_trade and confidence >= config.MIN_ENTRY_CONFIDENCE and direction != "flat" and atr > 0:
                    size = calculate_position_size(equity, confidence,
                                                   logger.running_win_rate(),
                                                   logger.running_avg_win(),
                                                   logger.running_avg_loss())
                    side = "buy" if direction == "long" else "sell"
                    sl_price = round(mark_price + (-atr if direction == "long" else atr) * config.STOP_LOSS_ATR_MULT, 2)
                    tp_price = round(mark_price + (atr if direction == "long" else -atr) * config.TAKE_PROFIT_ATR_MULT, 2)

                    if risk.validate_sl_tp(direction, mark_price, sl_price, tp_price):
                        notional = round(size * config.LEVERAGE)
                        print(f"\n[BTC] {direction.upper()} | "
                              f"${size:.2f}×{config.LEVERAGE}x = ${notional} notional | "
                              f"conf={confidence:.2f} | TP={tp_price:.2f} SL={sl_price:.2f}\n")
                        order = await loop.run_in_executor(
                            None,
                            lambda s=side, sz=size, sl=sl_price, tp=tp_price:
                                executor.open_position(SYM, s, sz, config.LEVERAGE, tp=tp, sl=sl)
                        )
                        if order:
                            in_position = True
                            risk.register_position_open(SYM)
                            logger.log_trade("OPEN", SYM, side, size,
                                             entry_price=mark_price, equity_after=equity,
                                             signals={"trend": trend_s.score, "mr": mr_s.score})

            # Dashboard
            ts = datetime.utcnow().strftime("%H:%M:%S")
            pct = (equity - config.STARTING_EQUITY) / config.STARTING_EQUITY * 100
            cooldown_remaining = max(0, COOLDOWN_SECONDS - (time.time() - last_exit_time))
            cd_str = f" | cooldown {int(cooldown_remaining)}s" if cooldown_remaining > 0 and not in_position else ""
            if pos:
                notional = round(pos.size * pos.entry_price)
                pos_str = f"{pos.side.upper()} ${notional}@{pos.leverage:.0f}x PnL={pos.unrealized_pnl:+.2f}"
            else:
                pos_str = "FLAT"
            print(f"[BTC {ts}] EQ=${equity:.2f} ({pct:+.1f}%) | {pos_str}{cd_str} | "
                  f"sig={direction}({confidence:.2f})")

            logger.log_tick(equity, 1 if pos else 0,
                            trend_s.score, mr_s.score, fund_s.score, direction, confidence)

            elapsed = time.time() - tick_start
            await asyncio.sleep(max(0, config.TICK_INTERVAL - elapsed))

        except KeyboardInterrupt:
            print("\n[BTC] Shutting down.")
            break
        except Exception as e:
            print(f"[BTC] ERROR: {type(e).__name__}: {e}")
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
