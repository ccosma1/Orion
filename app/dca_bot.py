"""Paper DCA bot: daily / weekly / monthly (or custom hours) scheduled buys."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.alerts import add_alert
from app.db import dumps, get_db, loads, row_to_dict, rows_to_list, utcnow
from app.manual_trade import place_manual_trade
from app.wallet import get_wallet, require_wallet

# Named schedules → hours
SCHEDULES = {
    "hourly": {"hours": 1.0, "label": "Hourly"},
    "daily": {"hours": 24.0, "label": "Daily"},
    "weekly": {"hours": 24.0 * 7, "label": "Weekly"},
    "monthly": {"hours": 24.0 * 30, "label": "Monthly (~30 days)"},
    "custom": {"hours": None, "label": "Custom hours"},
}


def schedule_presets() -> list[dict[str, Any]]:
    return [
        {"id": k, "label": v["label"], "hours": v["hours"]}
        for k, v in SCHEDULES.items()
    ]


def resolve_interval_hours(schedule: str | None, interval_hours: float | None) -> tuple[float, str]:
    """Return (hours, schedule_id)."""
    sid = (schedule or "daily").lower().strip()
    if sid not in SCHEDULES:
        # allow numeric-like aliases
        if sid in ("week", "7d"):
            sid = "weekly"
        elif sid in ("month", "30d"):
            sid = "monthly"
        elif sid in ("day", "24h"):
            sid = "daily"
        else:
            sid = "custom"
    if sid == "custom" or SCHEDULES[sid]["hours"] is None:
        hours = max(0.25, float(interval_hours or 24))
        return hours, "custom"
    return float(SCHEDULES[sid]["hours"]), sid


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS dca_bots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            symbol TEXT NOT NULL,
            amount_quote REAL NOT NULL,
            interval_hours REAL NOT NULL,
            stop_loss_pct REAL NOT NULL,
            take_profit_pct REAL NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            next_run_at TEXT NOT NULL,
            last_run_at TEXT,
            runs INTEGER NOT NULL DEFAULT 0,
            total_spent REAL NOT NULL DEFAULT 0,
            meta_json TEXT
        )
        """
    )


def list_dca_bots() -> list[dict[str, Any]]:
    with get_db() as conn:
        _ensure(conn)
        rows = rows_to_list(conn.execute("SELECT * FROM dca_bots ORDER BY id DESC").fetchall())
    for r in rows:
        meta = loads(r.get("meta_json"), {}) or {}
        r["meta"] = meta
        r["active"] = bool(r.get("active"))
        r["schedule"] = meta.get("schedule") or "custom"
        r["schedule_label"] = meta.get("schedule_label") or _label_for_hours(float(r.get("interval_hours") or 0))
    return rows


def _label_for_hours(hours: float) -> str:
    for sid, conf in SCHEDULES.items():
        if conf["hours"] is not None and abs(conf["hours"] - hours) < 0.01:
            return conf["label"]
    if abs(hours - 168) < 0.1:
        return "Weekly"
    if abs(hours - 720) < 1 or abs(hours - 730) < 5:
        return "Monthly"
    return f"Every {hours:g}h"


def create_dca_bot(
    *,
    symbol: str,
    amount_quote: float,
    interval_hours: float | None = 24,
    schedule: str | None = "daily",
    stop_loss_pct: float = 0.05,
    take_profit_pct: float = 0.1,
    run_immediately: bool = True,
) -> dict[str, Any]:
    require_wallet()
    symbol = symbol if "/" in symbol else f"{symbol}/USDT"
    amount_quote = float(amount_quote)
    hours, schedule_id = resolve_interval_hours(schedule, interval_hours)
    if amount_quote < 1:
        raise ValueError("DCA amount must be at least 1")

    now = datetime.now(timezone.utc)
    next_run = now if run_immediately else now + timedelta(hours=hours)
    label = SCHEDULES.get(schedule_id, {}).get("label") or _label_for_hours(hours)
    meta = {
        "mode": "paper",
        "schedule": schedule_id,
        "schedule_label": label,
    }
    with get_db() as conn:
        _ensure(conn)
        cur = conn.execute(
            """
            INSERT INTO dca_bots (
                created_at, symbol, amount_quote, interval_hours, stop_loss_pct, take_profit_pct,
                active, next_run_at, runs, total_spent, meta_json
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, 0, 0, ?)
            """,
            (
                utcnow(),
                symbol,
                amount_quote,
                hours,
                stop_loss_pct,
                take_profit_pct,
                next_run.replace(microsecond=0).isoformat(),
                dumps(meta),
            ),
        )
        bot_id = int(cur.lastrowid)
    add_alert("info", "DCA bot created", f"{symbol} · {amount_quote} · {label}")
    if run_immediately:
        run_due_dca_bots()
    return get_dca_bot(bot_id)  # type: ignore


def get_dca_bot(bot_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        _ensure(conn)
        row = row_to_dict(conn.execute("SELECT * FROM dca_bots WHERE id = ?", (bot_id,)).fetchone())
    if not row:
        return None
    meta = loads(row.get("meta_json"), {}) or {}
    row["meta"] = meta
    row["active"] = bool(row.get("active"))
    row["schedule"] = meta.get("schedule") or "custom"
    row["schedule_label"] = meta.get("schedule_label") or _label_for_hours(float(row.get("interval_hours") or 0))
    return row


def set_dca_active(bot_id: int, active: bool) -> dict[str, Any]:
    with get_db() as conn:
        _ensure(conn)
        conn.execute("UPDATE dca_bots SET active = ? WHERE id = ?", (1 if active else 0, bot_id))
    bot = get_dca_bot(bot_id)
    if not bot:
        raise ValueError("DCA bot not found")
    return bot


def delete_dca_bot(bot_id: int) -> dict[str, Any]:
    with get_db() as conn:
        _ensure(conn)
        conn.execute("DELETE FROM dca_bots WHERE id = ?", (bot_id,))
    return {"ok": True, "id": bot_id}


def run_due_dca_bots() -> dict[str, Any]:
    """Execute any DCA buys that are due (paper). Safe no-op if no wallet."""
    if not get_wallet():
        return {"ran": 0, "results": [], "skipped": "no_wallet"}
    now = datetime.now(timezone.utc)
    results = []
    with get_db() as conn:
        _ensure(conn)
        bots = rows_to_list(conn.execute("SELECT * FROM dca_bots WHERE active = 1").fetchall())

    for bot in bots:
        try:
            next_run = datetime.fromisoformat(str(bot["next_run_at"]).replace("Z", "+00:00"))
            if next_run.tzinfo is None:
                next_run = next_run.replace(tzinfo=timezone.utc)
        except Exception:
            next_run = now
        if next_run > now:
            continue
        hours = float(bot["interval_hours"] or 24)
        try:
            # xPortal LIVE: each DCA creates a guided intent + paper mirror (user signs in xPortal)
            # CEX LIVE: keep force paper for auto DCA (never auto-spend on CEX without intent)
            from app.wallet import get_wallet, is_live_session

            w = get_wallet()
            xportal_live = bool(
                is_live_session() and w and w.get("provider") == "xportal"
            )
            fill = place_manual_trade(
                symbol=bot["symbol"],
                action="buy",
                amount_usdt=float(bot["amount_quote"]),
                stop_loss_pct=float(bot["stop_loss_pct"]),
                take_profit_pct=float(bot["take_profit_pct"]),
                slippage_pct=0.001,
                rationale=f"DCA bot #{bot['id']} scheduled buy"
                + (" [xPortal guided]" if xportal_live else " [paper-only auto]"),
                force_paper=not xportal_live,
            )
            next_at = (now + timedelta(hours=hours)).replace(microsecond=0).isoformat()
            with get_db() as conn:
                conn.execute(
                    """
                    UPDATE dca_bots SET last_run_at = ?, next_run_at = ?, runs = runs + 1,
                      total_spent = total_spent + ? WHERE id = ?
                    """,
                    (utcnow(), next_at, float(bot["amount_quote"]), bot["id"]),
                )
            add_alert(
                "success",
                f"DCA buy {bot['symbol']}",
                f"Bot #{bot['id']} spent {bot['amount_quote']}",
            )
            results.append({"id": bot["id"], "status": "filled", "fill": fill.get("status")})
        except Exception as exc:
            add_alert("warn", f"DCA bot #{bot['id']} failed", str(exc))
            next_at = (now + timedelta(hours=hours)).replace(microsecond=0).isoformat()
            with get_db() as conn:
                conn.execute(
                    "UPDATE dca_bots SET last_run_at = ?, next_run_at = ? WHERE id = ?",
                    (utcnow(), next_at, bot["id"]),
                )
            results.append({"id": bot["id"], "status": "error", "error": str(exc)})

    return {"ran": len(results), "results": results}
