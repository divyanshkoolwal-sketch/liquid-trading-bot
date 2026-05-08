import os
from dotenv import load_dotenv

load_dotenv()

LIQUID_API_KEY = os.getenv("LIQUID_API_KEY")
LIQUID_API_SECRET = os.getenv("LIQUID_API_SECRET")

# === ONE symbol, maximum leverage, maximum size ===
SYMBOLS = ["BTC-PERP"]
PRIMARY_SYMBOL = "BTC-PERP"
STARTING_EQUITY = 64.25   # current equity

# === Timing — 3s tick for fast reaction ===
TICK_INTERVAL = 3
CANDLE_INTERVAL_TREND = "1m"   # 1m candles = faster signal generation
CANDLE_INTERVAL_MR = "1m"

# === Leverage & Sizing ===
# BTC-PERP max leverage is 40x
# $93 × 85% = $79 margin × 40x = ~$3,160 notional
# Every 1% BTC move = ~$31 profit/loss
LEVERAGE = 40
MAX_LEVERAGE = 40
MAX_POSITION_PCT = 0.85
MAX_POSITIONS = 1
MIN_POSITION_USD = 15.0

# === Signal Parameters — tuned for 1m candles ===
EMA_FAST = 5       # faster crossover on 1m
EMA_SLOW = 13      # faster crossover on 1m
ADX_PERIOD = 10    # shorter ADX for 1m
ADX_THRESHOLD = 12 # fire more often
BB_PERIOD = 15
BB_STD = 1.8       # slightly tighter bands for 1m
RSI_PERIOD = 10    # faster RSI
RSI_OVERBOUGHT = 68
RSI_OVERSOLD = 32
FUNDING_THRESHOLD = 0.0001

# === Risk Management ===
STOP_LOSS_ATR_MULT = 1.2    # 1.2× ATR stop
TAKE_PROFIT_ATR_MULT = 2.5  # 2.5× ATR target — faster TP hits on 1m
MAX_DRAWDOWN_PCT = 0.35
CIRCUIT_BREAKER_COOLDOWN = 180   # 3 min cooldown
TRAILING_STOP_ACTIVATION = 0.004 # activate at 0.4% profit
TRAILING_STOP_DISTANCE = 0.002   # trail 0.2% behind
MAX_POSITION_DURATION = 1800     # force close after 30 min
STALE_ORDER_TIMEOUT = 60
MAX_DAILY_LOSS_PCT = 0.50

CANDLE_HISTORY_COUNT = 200

# === Entry gate ===
# Only open a new position when confidence is THIS high.
# Higher = fewer trades = less fee drag. Each trade costs ~$3 to open.
# At conf=0.25 we expect maybe 3-5 trades per hour — quality over quantity.
MIN_ENTRY_CONFIDENCE = 0.25
