from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from models import MarketSnapshot, PositionSnapshot, Signal

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS collection_runs(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, assets INTEGER NOT NULL,
 snapshots INTEGER NOT NULL, errors INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS market_snapshots(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, symbol TEXT NOT NULL,
 mark_price REAL NOT NULL, mid_price REAL NOT NULL, oracle_price REAL NOT NULL,
 prev_day_price REAL NOT NULL, daily_change REAL NOT NULL, funding REAL NOT NULL,
 premium REAL NOT NULL, open_interest REAL NOT NULL, day_notional_volume REAL NOT NULL,
 bid REAL NOT NULL, ask REAL NOT NULL, spread_pct REAL NOT NULL,
 sz_decimals INTEGER NOT NULL, max_leverage INTEGER NOT NULL, raw_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS signals(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, symbol TEXT NOT NULL,
 action TEXT NOT NULL, side TEXT NOT NULL, score REAL NOT NULL,
 reference_price REAL NOT NULL, size REAL NOT NULL, leverage INTEGER NOT NULL,
 thesis TEXT NOT NULL, strategy TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'CANDIDATE',
 order_id TEXT, response_json TEXT
);
CREATE TABLE IF NOT EXISTS execution_events(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, symbol TEXT NOT NULL,
 action TEXT NOT NULL, status TEXT NOT NULL, detail_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fills(
 tid TEXT PRIMARY KEY, ts TEXT NOT NULL, symbol TEXT NOT NULL,
 side TEXT NOT NULL, price REAL NOT NULL, size REAL NOT NULL,
 closed_pnl REAL NOT NULL, fee REAL NOT NULL DEFAULT 0, raw_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_positions(
 id INTEGER PRIMARY KEY, ts TEXT NOT NULL, symbol TEXT NOT NULL,
 side TEXT NOT NULL, size REAL NOT NULL, entry_price REAL NOT NULL,
 mark_price REAL NOT NULL, position_value REAL NOT NULL, margin_used REAL NOT NULL,
 unrealized_pnl REAL NOT NULL, leverage_type TEXT NOT NULL,
 leverage_value REAL NOT NULL, status TEXT NOT NULL DEFAULT 'OPEN'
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
        if "fee" not in {r[1] for r in self.conn.execute("PRAGMA table_info(fills)")}:
            self.conn.execute("ALTER TABLE fills ADD COLUMN fee REAL NOT NULL DEFAULT 0")
            self.conn.commit()

    def run(self, assets: int, snapshots: int, errors: int):
        self.conn.execute(
            "INSERT INTO collection_runs(ts,assets,snapshots,errors) VALUES(?,?,?,?)",
            (now(), assets, snapshots, errors),
        )
        self.conn.commit()

    def market(self, snapshot: MarketSnapshot, raw: dict | None = None):
        self.conn.execute(
            """INSERT INTO market_snapshots(
            ts,symbol,mark_price,mid_price,oracle_price,prev_day_price,daily_change,
            funding,premium,open_interest,day_notional_volume,bid,ask,spread_pct,
            sz_decimals,max_leverage,raw_json)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                now(),
                snapshot.symbol,
                snapshot.mark_price,
                snapshot.mid_price,
                snapshot.oracle_price,
                snapshot.prev_day_price,
                snapshot.daily_change,
                snapshot.funding,
                snapshot.premium,
                snapshot.open_interest,
                snapshot.day_notional_volume,
                snapshot.bid,
                snapshot.ask,
                snapshot.spread_pct,
                snapshot.sz_decimals,
                snapshot.max_leverage,
                json.dumps(raw or snapshot.__dict__, separators=(",", ":")),
            ),
        )

    def signal(self, signal: Signal):
        self.conn.execute(
            """INSERT INTO signals(
            ts,symbol,action,side,score,reference_price,size,leverage,thesis,strategy)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                now(),
                signal.symbol,
                signal.action,
                signal.side,
                signal.score,
                signal.reference_price,
                signal.size,
                signal.leverage,
                signal.thesis,
                signal.strategy,
            ),
        )
        self.conn.commit()

    def record_execution(self, signal_id: int, symbol: str, action: str, response: dict):
        from public_data import response_status

        accepted, venue_status, parsed_order_id = response_status(response)
        statuses = (((response or {}).get("response") or {}).get("data") or {}).get("statuses") or []
        order_id = None
        status = "submitted"
        if statuses:
            first = statuses[0]
            if "resting" in first:
                order_id = str(first["resting"].get("oid"))
                status = "resting"
            elif "filled" in first:
                order_id = str(first["filled"].get("oid") or "") or None
                status = "filled"
            elif "error" in first:
                status = "rejected"
        if not accepted:
            status = "rejected"
        elif venue_status in {"filled", "resting"}:
            status = venue_status
        order_id = parsed_order_id or order_id
        self.conn.execute(
            "UPDATE signals SET status=?, order_id=?, response_json=? WHERE id=?",
            (status.upper(), order_id, json.dumps(response, separators=(",", ":")), signal_id),
        )
        self.conn.execute(
            "INSERT INTO execution_events(ts,symbol,action,status,detail_json) VALUES(?,?,?,?,?)",
            (now(), symbol, action, status.upper(), json.dumps(response, separators=(",", ":"))),
        )
        self.conn.commit()
        return accepted

    def sync_fills(self, fills: list[dict]):
        for fill in fills:
            milliseconds = int(fill.get("time") or 0)
            ts = datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat()
            tid = str(fill.get("tid") or fill.get("hash") or f"{milliseconds}:{fill.get('coin')}:{fill.get('px')}:{fill.get('sz')}")
            self.conn.execute(
                """INSERT OR IGNORE INTO fills(tid,ts,symbol,side,price,size,closed_pnl,fee,raw_json)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (tid, ts, str(fill.get("coin") or ""), str(fill.get("side") or ""),
                 float(fill.get("px") or 0), float(fill.get("sz") or 0),
                 float(fill.get("closedPnl") or 0), float(fill.get("fee") or 0),
                 json.dumps(fill, separators=(",", ":"))),
            )
        self.conn.commit()

    def daily_realized_pnl(self) -> float:
        day = datetime.now(timezone.utc).date().isoformat()
        row = self.conn.execute(
            "SELECT COALESCE(SUM(closed_pnl),0) - COALESCE(SUM(fee),0) "
            "FROM fills WHERE substr(ts,1,10)=?", (day,)
        ).fetchone()
        return float(row[0])

    def sync_positions(self, positions: list[PositionSnapshot]):
        self.conn.execute("DELETE FROM live_positions")
        for position in positions:
            self.conn.execute(
                """INSERT INTO live_positions(
                ts,symbol,side,size,entry_price,mark_price,position_value,margin_used,
                unrealized_pnl,leverage_type,leverage_value,status)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    now(),
                    position.symbol,
                    position.side,
                    position.size,
                    position.entry_price,
                    position.mark_price,
                    position.position_value,
                    position.margin_used,
                    position.unrealized_pnl,
                    position.leverage_type,
                    position.leverage_value,
                    position.status,
                ),
            )
        self.conn.commit()

    def open_positions(self) -> list[dict]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM live_positions WHERE status='OPEN' ORDER BY symbol"
            )
        ]

    def open_position_symbols(self) -> set[str]:
        return {r[0] for r in self.conn.execute("SELECT symbol FROM live_positions WHERE status='OPEN'")}

    def latest(self, table: str, limit=20) -> list[dict]:
        allowed = {
            "collection_runs",
            "market_snapshots",
            "signals",
            "execution_events",
            "live_positions",
            "gpu_runs",
        }
        if table not in allowed:
            raise ValueError("invalid table")
        return [
            dict(r)
            for r in self.conn.execute(
                f"SELECT * FROM {table} ORDER BY id DESC LIMIT ?", (limit,)
            )
        ]

    def counts(self) -> dict:
        result = {}
        for table in (
            "collection_runs",
            "market_snapshots",
            "signals",
            "execution_events",
            "live_positions",
            "gpu_runs",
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
            dict(r)
            for r in self.conn.execute(
                """SELECT symbol,ts,mark_price,daily_change,day_notional_volume
                FROM market_snapshots ORDER BY symbol,id"""
            )
        ]
        result = []
        by_symbol = {}
        for row in rows:
            by_symbol.setdefault(row["symbol"], []).append(row)
        for series in by_symbol.values():
            for current, future in zip(series, series[1:]):
                result.append(
                    {
                        "price": float(current["mark_price"]),
                        "daily_change": float(current["daily_change"]),
                        "volume": float(current["day_notional_volume"]),
                        "target": float(future["mark_price"] > current["mark_price"]),
                    }
                )
        return result

    def training_readiness(self) -> dict:
        symbols = [
            dict(r)
            for r in self.conn.execute(
                """SELECT symbol,COUNT(*) AS snapshots,MIN(ts) AS first_ts,
                MAX(ts) AS last_ts FROM market_snapshots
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

    def gpu_run(self, device, rows, epochs, loss, artifact, status="complete"):
        self.conn.execute(
            """INSERT INTO gpu_runs(ts,device,rows,epochs,loss,artifact,status)
            VALUES(?,?,?,?,?,?,?)""",
            (now(), device, rows, epochs, loss, artifact, status),
        )
        self.conn.commit()

    def close(self):
        self.conn.close()
