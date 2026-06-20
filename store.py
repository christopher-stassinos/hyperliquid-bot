from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS collection_runs(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, underlyings INTEGER NOT NULL,
 contracts INTEGER NOT NULL, errors INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS underlying_snapshots(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, symbol TEXT NOT NULL,
 price REAL NOT NULL, daily_change REAL NOT NULL, volume REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS option_snapshots(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, underlying TEXT NOT NULL,
 symbol TEXT NOT NULL, option_type TEXT, strike REAL, expiration TEXT,
 bid REAL, ask REAL, delta REAL, gamma REAL, theta REAL, vega REAL,
 iv REAL, open_interest INTEGER, raw_json TEXT
);
CREATE TABLE IF NOT EXISTS signals(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, underlying TEXT NOT NULL,
 option_symbol TEXT NOT NULL, action TEXT NOT NULL, score REAL NOT NULL,
 premium REAL NOT NULL, quantity INTEGER NOT NULL, thesis TEXT NOT NULL,
 strategy TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'CANDIDATE'
);
CREATE TABLE IF NOT EXISTS gpu_runs(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, device TEXT NOT NULL,
 rows INTEGER NOT NULL, epochs INTEGER NOT NULL, loss REAL NOT NULL,
 artifact TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_positions(
 id INTEGER PRIMARY KEY, opened_at TEXT NOT NULL, signal_id INTEGER NOT NULL UNIQUE,
 underlying TEXT NOT NULL, option_symbol TEXT NOT NULL UNIQUE, side TEXT NOT NULL,
 quantity INTEGER NOT NULL, entry_price REAL NOT NULL, current_price REAL NOT NULL,
 invested REAL NOT NULL, current_value REAL NOT NULL, unrealized_pnl REAL NOT NULL,
 status TEXT NOT NULL DEFAULT 'OPEN'
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def run(self, underlyings: int, contracts: int, errors: int):
        self.conn.execute(
            "INSERT INTO collection_runs(ts,underlyings,contracts,errors) VALUES(?,?,?,?)",
            (now(), underlyings, contracts, errors),
        )
        self.conn.commit()

    def underlying(self, symbol: str, price: float, change: float, volume: float):
        self.conn.execute(
            """INSERT INTO underlying_snapshots(ts,symbol,price,daily_change,volume)
            VALUES(?,?,?,?,?)""", (now(), symbol, price, change, volume),
        )

    def option(self, row: dict):
        self.conn.execute(
            """INSERT INTO option_snapshots(ts,underlying,symbol,option_type,
            strike,expiration,bid,ask,delta,gamma,theta,vega,iv,open_interest,raw_json)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                now(), row["underlying"], row["symbol"], row["option_type"],
                row["strike"], row["expiration"], row["bid"], row["ask"],
                row["delta"], row["gamma"], row["theta"], row["vega"],
                row["iv"], row["open_interest"],
                json.dumps(row.get("raw", {}), separators=(",", ":")),
            ),
        )

    def signal(self, signal):
        self.conn.execute(
            """INSERT INTO signals(ts,underlying,option_symbol,action,score,premium,
            quantity,thesis,strategy) VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                now(), signal.underlying, signal.option_symbol, signal.action,
                signal.score, signal.premium, signal.quantity, signal.thesis,
                signal.strategy,
            ),
        )
        self.conn.commit()

    def paper_fill(self, signal_id: int, signal, fill_price: float):
        invested = fill_price * 100 * signal.quantity
        self.conn.execute(
            """INSERT INTO paper_positions(
            opened_at,signal_id,underlying,option_symbol,side,quantity,entry_price,
            current_price,invested,current_value,unrealized_pnl,status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,'OPEN')""",
            (
                now(), signal_id, signal.underlying, signal.option_symbol,
                signal.action, signal.quantity, fill_price, fill_price,
                invested, invested, 0.0,
            ),
        )
        self.conn.execute(
            "UPDATE signals SET status='PAPER_FILLED' WHERE id=?", (signal_id,)
        )
        self.conn.commit()

    def open_paper_positions(self) -> list[dict]:
        return [
            dict(r) for r in self.conn.execute(
                "SELECT * FROM paper_positions WHERE status='OPEN' ORDER BY id DESC"
            )
        ]

    def open_option_symbols(self) -> set[str]:
        return {
            r[0] for r in self.conn.execute(
                "SELECT option_symbol FROM paper_positions WHERE status='OPEN'"
            )
        }

    def mark_paper_positions(self):
        positions = self.open_paper_positions()
        for position in positions:
            quote = self.conn.execute(
                """SELECT bid,ask FROM option_snapshots WHERE symbol=?
                ORDER BY id DESC LIMIT 1""", (position["option_symbol"],)
            ).fetchone()
            if not quote:
                continue
            bid, ask = float(quote["bid"] or 0), float(quote["ask"] or 0)
            mark = (bid + ask) / 2 if bid and ask else bid or ask
            current = mark * 100 * position["quantity"]
            pnl = current - position["invested"]
            self.conn.execute(
                """UPDATE paper_positions SET current_price=?,current_value=?,
                unrealized_pnl=? WHERE id=?""",
                (mark, current, pnl, position["id"]),
            )
        self.conn.commit()

    def gpu_run(self, device, rows, epochs, loss, artifact, status="complete"):
        self.conn.execute(
            """INSERT INTO gpu_runs(ts,device,rows,epochs,loss,artifact,status)
            VALUES(?,?,?,?,?,?,?)""",
            (now(), device, rows, epochs, loss, artifact, status),
        )
        self.conn.commit()

    def latest(self, table: str, limit=20) -> list[dict]:
        allowed = {
            "collection_runs", "underlying_snapshots", "option_snapshots",
            "signals", "gpu_runs",
            "paper_positions",
        }
        if table not in allowed:
            raise ValueError("invalid table")
        return [
            dict(r) for r in self.conn.execute(
                f"SELECT * FROM {table} ORDER BY id DESC LIMIT ?", (limit,)
            )
        ]

    def counts(self) -> dict:
        result = {}
        for table in (
            "collection_runs", "underlying_snapshots", "option_snapshots",
            "signals", "gpu_runs",
            "paper_positions",
        ):
            result[table] = self.conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
        result["database_bytes"] = (
            self.conn.execute("PRAGMA page_count").fetchone()[0]
            * self.conn.execute("PRAGMA page_size").fetchone()[0]
        )
        return result

    def training_rows(self) -> list[dict]:
        rows = [
            dict(r) for r in self.conn.execute(
                """SELECT symbol,ts,price,daily_change,volume
                FROM underlying_snapshots ORDER BY symbol,id"""
            )
        ]
        result = []
        by_symbol = {}
        for row in rows:
            by_symbol.setdefault(row["symbol"], []).append(row)
        for series in by_symbol.values():
            for current, future in zip(series, series[1:]):
                result.append({
                    "price": float(current["price"]),
                    "daily_change": float(current["daily_change"]),
                    "volume": float(current["volume"]),
                    "target": float(future["price"] > current["price"]),
                })
        return result

    def training_readiness(self) -> dict:
        symbols = [
            dict(r) for r in self.conn.execute(
                """SELECT symbol,COUNT(*) AS snapshots,MIN(ts) AS first_ts,
                MAX(ts) AS last_ts FROM underlying_snapshots
                GROUP BY symbol ORDER BY symbol"""
            )
        ]
        labeled_rows = sum(max(int(x["snapshots"]) - 1, 0) for x in symbols)
        return {
            "symbols": symbols,
            "symbol_count": len(symbols),
            "snapshots": sum(int(x["snapshots"]) for x in symbols),
            "labeled_rows": labeled_rows,
            "minimum_labeled_rows": 64,
            "recommended_labeled_rows": 500,
            "ready": labeled_rows >= 64,
        }

    def close(self):
        self.conn.close()
