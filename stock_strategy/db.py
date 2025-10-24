import os
import sqlite3
import json
import datetime as dt
from typing import List, Dict

# 数据库路径：项目根目录下
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "stock_strategy.db")


def init_db(db_path: str = DB_PATH):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    # watchlist：当前Top20
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS watchlist (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            probability REAL,
            reason TEXT,
            features_json TEXT,
            added_date TEXT,
            updated_at TEXT
        )
        """
    )
    # predictions：每次评估记录
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            symbol TEXT,
            name TEXT,
            probability REAL,
            reason TEXT,
            features_json TEXT,
            created_at TEXT
        )
        """
    )
    # 索引
    cur.execute("CREATE INDEX IF NOT EXISTS idx_predictions_date ON predictions(date)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_predictions_symbol ON predictions(symbol)")

    conn.commit()
    conn.close()


def replace_watchlist(entries: List[Dict], db_path: str = DB_PATH):
    """用传入entries完全替换watchlist（用于每日Top20刷新）。"""
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("DELETE FROM watchlist")
    today = dt.date.today().isoformat()
    now = dt.datetime.now().isoformat(timespec="seconds")
    for e in entries:
        cur.execute(
            """
            INSERT INTO watchlist(symbol, name, probability, reason, features_json, added_date, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                e.get("symbol"),
                e.get("name"),
                float(e.get("probability", 0.0)),
                e.get("reason", ""),
                json.dumps(e.get("features", {}), ensure_ascii=False),
                today,
                now,
            ),
        )
    conn.commit()
    conn.close()


def insert_prediction(record: Dict, db_path: str = DB_PATH):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    today = dt.date.today().isoformat()
    now = dt.datetime.now().isoformat(timespec="seconds")
    cur.execute(
        """
        INSERT INTO predictions(date, symbol, name, probability, reason, features_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            today,
            record.get("symbol"),
            record.get("name"),
            float(record.get("probability", 0.0)),
            record.get("reason", ""),
            json.dumps(record.get("features", {}), ensure_ascii=False),
            now,
        ),
    )
    conn.commit()
    conn.close()


def get_watchlist(db_path: str = DB_PATH) -> List[Dict]:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT symbol, name, probability, reason, features_json, added_date, updated_at FROM watchlist")
    rows = cur.fetchall()
    conn.close()
    out = []
    for r in rows:
        out.append({
            "symbol": r[0],
            "name": r[1],
            "probability": float(r[2]) if r[2] is not None else 0.0,
            "reason": r[3] or "",
            "features": json.loads(r[4]) if r[4] else {},
            "added_date": r[5],
            "updated_at": r[6],
        })
    return out


def delete_from_watchlist(symbol: str, db_path: str = DB_PATH):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))
    conn.commit()
    conn.close()