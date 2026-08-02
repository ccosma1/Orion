"""
LIVE order journal: persist exchange order ids BEFORE local ledger writes.

If paper ledger fails after a LIVE fill, we still have a row to reconcile.
"""

from __future__ import annotations

from typing import Any

from app.db import dumps, get_db, loads, rows_to_list, utcnow


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS live_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            provider TEXT NOT NULL,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL,
            notional REAL,
            order_id TEXT,
            status TEXT NOT NULL,
            ledger_synced INTEGER NOT NULL DEFAULT 0,
            meta_json TEXT
        )
        """
    )


def record_live_order(
    *,
    provider: str,
    symbol: str,
    side: str,
    notional: float | None,
    order_id: str | None,
    status: str = "exchange_filled",
    meta: dict[str, Any] | None = None,
) -> int:
    """Insert journal row; returns id. Call immediately after exchange success."""
    now = utcnow()
    with get_db() as conn:
        _ensure(conn)
        cur = conn.execute(
            """
            INSERT INTO live_orders
              (created_at, updated_at, provider, symbol, side, notional, order_id, status, ledger_synced, meta_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                now,
                now,
                provider,
                symbol,
                side,
                float(notional or 0),
                str(order_id) if order_id is not None else None,
                status,
                dumps(meta or {}),
            ),
        )
        return int(cur.lastrowid)


def mark_ledger_synced(journal_id: int, *, extra_meta: dict[str, Any] | None = None) -> None:
    now = utcnow()
    with get_db() as conn:
        _ensure(conn)
        row = conn.execute("SELECT meta_json FROM live_orders WHERE id = ?", (journal_id,)).fetchone()
        meta = loads(row["meta_json"]) if row and row["meta_json"] else {}
        if extra_meta:
            meta.update(extra_meta)
        conn.execute(
            """
            UPDATE live_orders
            SET ledger_synced = 1, status = 'synced', updated_at = ?, meta_json = ?
            WHERE id = ?
            """,
            (now, dumps(meta), journal_id),
        )


def mark_ledger_failed(journal_id: int, reason: str) -> None:
    now = utcnow()
    with get_db() as conn:
        _ensure(conn)
        row = conn.execute("SELECT meta_json FROM live_orders WHERE id = ?", (journal_id,)).fetchone()
        meta = loads(row["meta_json"]) if row and row["meta_json"] else {}
        meta["ledger_error"] = reason
        conn.execute(
            """
            UPDATE live_orders
            SET status = 'ledger_failed', updated_at = ?, meta_json = ?
            WHERE id = ?
            """,
            (now, dumps(meta), journal_id),
        )


def list_unsynced(limit: int = 50) -> list[dict[str, Any]]:
    with get_db() as conn:
        _ensure(conn)
        rows = conn.execute(
            """
            SELECT * FROM live_orders
            WHERE ledger_synced = 0
            ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        out = rows_to_list(rows)
        for r in out:
            r["meta"] = loads(r.pop("meta_json", None) or "{}")
        return out


def reconcile_summary() -> dict[str, Any]:
    """Surface any exchange fills not mirrored on local ledger."""
    pending = list_unsynced(100)
    failed = [p for p in pending if p.get("status") == "ledger_failed"]
    return {
        "unsynced_count": len(pending),
        "ledger_failed_count": len(failed),
        "items": pending[:20],
        "ok": len(failed) == 0,
        "note": (
            "No LIVE ledger gaps."
            if not pending
            else "Some LIVE orders need manual reconcile — check exchange and re-open Orion."
        ),
    }
