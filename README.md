# Liquid Perpetual Futures Trading Bot

Autonomous trading bot for the Liquid hackathon. Trades BTC-PERP perpetual futures via the `liquidtrading-python` SDK using a multi-signal ensemble strategy with strict risk management.

## Setup

```bash
# Install dependencies
pip install -r requirements.txt

# Configure API keys
cp .env.example .env
# Edit .env and add your Liquid API key + secret
# Sign up at app.tryliquid.xyz with code BABHACK
```

## Run

```bash
python main.py
```

## Architecture

**Signal Engine (3 uncorrelated signals)**
- `signals/trend.py` — EMA(8/21) crossover filtered by ADX(14). Only fires when ADX > 20 (confirmed trend).
- `signals/mean_reversion.py` — Bollinger Bands(20, 2σ) + RSI(14). Fires when price is at band extreme AND RSI confirms.
- `signals/funding.py` — Goes against crowded side when funding rate is extreme (>0.01%).

**Ensemble (`ensemble.py`)**
Weights signals by market regime (ADX-detected). Trending → weight trend 60%. Ranging → weight mean-reversion 60%. Minimum 20% confidence to trade.

**Position Sizing (`position_sizer.py`)**
Half-Kelly criterion scaled by ensemble confidence. Grows bets as win rate rises, shrinks when losing.

**Risk Management (`risk_manager.py`)**
- Max leverage: 5x (default 3x)
- SL at 1.5x ATR, TP at 3x ATR (minimum 1:2 R/R)
- Trailing stop activates at +1%, trails 0.5% behind
- 15% drawdown → 30-minute trading halt
- 20% daily loss → done for the day
- Force-close any position open > 2 hours

## Monitor

```bash
# Watch trade log
watch -n 5 "sqlite3 trades.db 'SELECT timestamp, action, side, size, pnl, equity_after FROM trades ORDER BY id DESC LIMIT 10;'"

# Watch equity curve
watch -n 5 "sqlite3 trades.db 'SELECT timestamp, equity FROM ticks ORDER BY id DESC LIMIT 5;'"
```

The console prints a status line every 5 seconds:
```
[14:32:05] EQ: $103.42 (+3.4%) | POS: BTC-PERP LONG $45 @ 3x | Sig: T:+0.53 MR:-0.09 F:+0.00 -> LONG (0.31) | Trades: 12 W:8 L:4 (67%)
```
