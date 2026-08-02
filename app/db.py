from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.config import get_settings


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolio (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    cash REAL NOT NULL,
    equity REAL NOT NULL,
    mode TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL UNIQUE,
    side TEXT NOT NULL,
    qty REAL NOT NULL,
    entry_price REAL NOT NULL,
    opened_at TEXT NOT NULL,
    strategy TEXT,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS bets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    qty REAL NOT NULL,
    price REAL NOT NULL,
    notional REAL NOT NULL,
    confidence REAL,
    strategy TEXT,
    rationale TEXT,
    mode TEXT NOT NULL,
    status TEXT NOT NULL,
    pnl REAL DEFAULT 0,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS strategies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT,
    score REAL DEFAULT 0,
    wins INTEGER DEFAULT 0,
    losses INTEGER DEFAULT 0,
    total_pnl REAL DEFAULT 0,
    last_used_at TEXT,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS research_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    regime TEXT,
    summary TEXT,
    scores_json TEXT,
    raw_json TEXT
);

CREATE TABLE IF NOT EXISTS equity_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    equity REAL NOT NULL,
    cash REAL NOT NULL,
    open_positions INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_date TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    title TEXT,
    body_md TEXT NOT NULL,
    metrics_json TEXT,
    best_strategy TEXT,
    worst_strategy TEXT
);

CREATE TABLE IF NOT EXISTS exchange_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exchange_id TEXT NOT NULL UNIQUE,
    api_key_enc TEXT NOT NULL,
    api_secret_enc TEXT NOT NULL,
    passphrase_enc TEXT,
    label TEXT,
    created_at TEXT NOT NULL,
    active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS cycle_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    message TEXT,
    decisions_json TEXT
);
"""


def init_db() -> None:
    settings = get_settings()
    with get_db() as conn:
        conn.executescript(SCHEMA)
        row = conn.execute("SELECT id FROM portfolio WHERE id = 1").fetchone()
        if not row:
            now = utcnow()
            conn.execute(
                "INSERT INTO portfolio (id, cash, equity, mode, updated_at) VALUES (1, ?, ?, ?, ?)",
                (settings.starting_equity, settings.starting_equity, settings.trading_mode, now),
            )
            conn.execute(
                "INSERT INTO equity_snapshots (created_at, equity, cash, open_positions) VALUES (?, ?, ?, 0)",
                (now, settings.starting_equity, settings.starting_equity),
            )
        # Seed strategy catalog
        seeds = [
            ("momentum_trend", "Short-term trend following on liquid pairs", 0.6),
            ("mean_reversion", "Fade overextended moves in ranges", 0.5),
            ("grid_dca", "Ladder entries around fair value", 0.45),
            ("arbitrage_scan", "Cross-venue price gaps (research / Phase 2)", 0.3),
            ("grok_discretionary", "Grok free-form decision with risk caps", 0.55),
        ]
        for name, desc, score in seeds:
            conn.execute(
                """
                INSERT OR IGNORE INTO strategies (name, description, score, wins, losses, total_pnl)
                VALUES (?, ?, ?, 0, 0, 0)
                """,
                (name, desc, score),
            )


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def rows_to_list(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [{k: r[k] for k in r.keys()} for r in rows]


def dumps(obj: Any) -> str:
    return json.dumps(obj, default=str)


def loads(s: str | None, default: Any = None) -> Any:
    if not s:
        return default
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return default
