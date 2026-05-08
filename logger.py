import sqlite3
import json
import time
from datetime import datetime
from typing import Optional


DB_PATH = "trades.db"


class TradeLogger:
    def __init__(self, db_path: str = DB_PATH, **kwargs):
        self.db_path = db_path
        self._init_db()
        self._trades: list[dict] = []

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.executescript("""
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                action TEXT,
                symbol TEXT,
                side TEXT,
                size REAL,
                entry_price REAL,
                exit_price REAL,
                pnl REAL,
                equity_after REAL,
                signals TEXT
            );

            CREATE TABLE IF NOT EXISTS ticks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                equity REAL,
                position_count INTEGER,
                trend_signal REAL,
                mr_signal REAL,
                funding_signal REAL,
                ensemble_direction TEXT,
                ensemble_confidence REAL
            );
        """)
        conn.commit()
        conn.close()

    def log_trade(self, action: str, symbol: str, side: str, size: float,
                  entry_price: float = 0.0, exit_price: float = 0.0,
                  pnl: float = 0.0, equity_after: float = 0.0,
                  signals: Optional[dict] = None):
        ts = datetime.utcnow().isoformat()
        signals_json = json.dumps(signals or {})
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT INTO trades (timestamp, action, symbol, side, size, entry_price, exit_price, pnl, equity_after, signals) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, action, symbol, side, size, entry_price, exit_price, pnl, equity_after, signals_json)
        )
        conn.commit()
        conn.close()
        # Keep in-memory for running stats
        if action in ("CLOSE", "SL_HIT", "TP_HIT"):
            self._trades.append({"pnl": pnl, "size": size})

    def log_tick(self, equity: float, position_count: int,
                 trend_signal: float, mr_signal: float, funding_signal: float,
                 direction: str, confidence: float):
        ts = datetime.utcnow().isoformat()
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT INTO ticks (timestamp, equity, position_count, trend_signal, mr_signal, funding_signal, ensemble_direction, ensemble_confidence) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, equity, position_count, trend_signal, mr_signal, funding_signal, direction, confidence)
        )
        conn.commit()
        conn.close()

    def log_error(self, error: str):
        ts = datetime.utcnow().strftime("%H:%M:%S")
        print(f"[{ts}] ERROR: {error}")

    def log_status(self, status: str, equity: float):
        ts = datetime.utcnow().strftime("%H:%M:%S")
        print(f"[{ts}] STATUS: {status} | EQ: ${equity:.2f}")

    def running_win_rate(self) -> float:
        if not self._trades:
            return 0.5
        wins = sum(1 for t in self._trades if t["pnl"] > 0)
        return wins / len(self._trades)

    def running_avg_win(self) -> float:
        wins = [t["pnl"] for t in self._trades if t["pnl"] > 0]
        return sum(wins) / len(wins) if wins else 0.0

    def running_avg_loss(self) -> float:
        losses = [abs(t["pnl"]) for t in self._trades if t["pnl"] < 0]
        return sum(losses) / len(losses) if losses else 0.0

    def print_status(self, equity: float, starting_equity: float, positions,
                     trend_score: float, mr_score: float, funding_score: float,
                     direction: str, confidence: float):
        ts = datetime.utcnow().strftime("%H:%M:%S")
        pct = ((equity - starting_equity) / starting_equity) * 100
        pct_str = f"+{pct:.1f}%" if pct >= 0 else f"{pct:.1f}%"

        if positions:
            pos_parts = []
            for p in positions:
                notional = p.size * p.entry_price if p.entry_price else p.size
                pnl_str = f" PnL={p.unrealized_pnl:+.2f}" if p.unrealized_pnl else ""
                pos_parts.append(f"{p.symbol} {p.side.upper()} ${notional:.0f}@{p.leverage:.0f}x{pnl_str}")
            pos_str = " | ".join(pos_parts)
        else:
            pos_str = "FLAT"

        total = len(self._trades)
        wins = sum(1 for t in self._trades if t["pnl"] > 0)
        win_pct = int(wins / total * 100) if total > 0 else 0

        print(f"[{ts}] EQ: ${equity:.2f} ({pct_str}) | {pos_str} | Trades: {total} W:{wins} L:{total-wins} ({win_pct}%)")
