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

    def close(self):
        self.conn.close()
