"""Simple in-app alert log."""

from __future__ import annotations

from typing import Any

from app.db import dumps, get_db, rows_to_list, utcnow


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            level TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT,
            meta_json TEXT
        )
        """
    )


def add_alert(level: str, title: str, body: str = "", meta: dict | None = None) -> None:
    with get_db() as conn:
        _ensure(conn)
        conn.execute(
            "INSERT INTO alerts (created_at, level, title, body, meta_json) VALUES (?, ?, ?, ?, ?)",
            (utcnow(), level, title, body, dumps(meta or {})),
        )


def list_alerts(limit: int = 40) -> list[dict[str, Any]]:
    with get_db() as conn:
        _ensure(conn)
        return rows_to_list(
            conn.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        )
